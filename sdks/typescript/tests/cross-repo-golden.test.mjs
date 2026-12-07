import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import sdk from '../src/index.ts';

const {
  LifeCycleModelSchema,
  ProcessSchema,
  collectClassificationIssues,
  createLifeCycleModel,
  createLifeCycleModelFromJSON,
  createProcess,
  createProcessFromJSON,
  datasetFromXml,
  datasetToXml,
  parseXml,
  validatePackageDir,
} = sdk;

const TEST_DIR = path.dirname(fileURLToPath(import.meta.url));
const FIXTURES_DIR = path.join(TEST_DIR, 'fixtures');
const GOLDEN_SINGLE_EXCHANGE_XML_PATH = path.join(
  FIXTURES_DIR,
  'golden-single-exchange-process.xml'
);
const GOLDEN_LIFE_CYCLE_MODEL_JSON_PATH = path.join(
  FIXTURES_DIR,
  'golden-life-cycle-model.json'
);

const REQUIRED_LCM_CAMEL_KEYS = [
  'lifeCycleModelDataSet',
  'lifeCycleModelInformation',
  'dataSetInformation',
  'common:UUID',
  'baseName',
  'treatmentStandardsRoutes',
  'mixAndLocationTypes',
  'functionalUnitFlowProperties',
  'classificationInformation',
  'quantitativeReference',
  'referenceToReferenceProcess',
  'processInstance',
  '@dataSetInternalID',
  '@multiplicationFactor',
  'referenceToProcess',
  'outputExchange',
  'downstreamProcess',
  'modellingAndValidation',
  'complianceDeclarations',
  'administrativeInformation',
  'common:commissionerAndGoal',
  'dataEntryBy',
  'common:timeStamp',
  'publicationAndOwnership',
  'common:dataSetVersion',
  'common:permanentDataSetURI',
];

function collectKeys(node, out = new Set()) {
  if (Array.isArray(node)) {
    for (const item of node) {
      collectKeys(item, out);
    }
    return out;
  }
  if (node && typeof node === 'object') {
    for (const [key, value] of Object.entries(node)) {
      out.add(key);
      collectKeys(value, out);
    }
  }
  return out;
}

function withTempPackageDir(category, fileName, payload, callback) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tidas-sdk-golden-'));
  try {
    fs.mkdirSync(path.join(dir, category), { recursive: true });
    fs.writeFileSync(
      path.join(dir, category, fileName),
      JSON.stringify(payload, null, 2),
      'utf8'
    );
    return callback(dir);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

function coerceXmlProcessNumerics(dataset) {
  const copy = structuredClone(dataset);
  const time = copy.processDataSet.processInformation.time;
  if (typeof time['common:referenceYear'] === 'string') {
    time['common:referenceYear'] = Number(time['common:referenceYear']);
  }
  return copy;
}

function coerceXmlLifeCycleModelNumerics(dataset) {
  const copy = structuredClone(dataset);
  const qref = copy.lifeCycleModelDataSet.lifeCycleModelInformation.quantitativeReference;
  if (typeof qref.referenceToReferenceProcess === 'string') {
    qref.referenceToReferenceProcess = Number(qref.referenceToReferenceProcess);
  }
  return copy;
}

test('golden single-exchange ILCD Process XML parses into a 1-element array, validates, and round-trips to JSON and XML', () => {
  const xmlText = fs.readFileSync(GOLDEN_SINGLE_EXCHANGE_XML_PATH, 'utf8');
  assert.strictEqual((xmlText.match(/<exchange\b/g) ?? []).length, 1);

  const parsedFromString = datasetFromXml(xmlText);
  const parsedFromBytes = parseXml(new TextEncoder().encode(xmlText));
  assert.deepStrictEqual(parsedFromBytes, parsedFromString);

  const rawExchanges = parsedFromString.processDataSet.exchanges.exchange;
  assert.ok(Array.isArray(rawExchanges), 'single <exchange> must parse as an array');
  assert.strictEqual(rawExchanges.length, 1);
  assert.strictEqual(rawExchanges[0]['@dataSetInternalID'], '1');
  assert.strictEqual(rawExchanges[0].exchangeDirection, 'Output');

  const normalized = coerceXmlProcessNumerics(parsedFromString);

  // Zod schema validation
  const zodResult = ProcessSchema.safeParse(normalized);
  assert.strictEqual(
    zodResult.success,
    true,
    zodResult.success ? '' : JSON.stringify(zodResult.error.issues)
  );

  // Entity validateEnhanced()
  const entity = createProcess(structuredClone(normalized));
  const enhanced = entity.validateEnhanced();
  assert.strictEqual(
    enhanced.success,
    true,
    enhanced.success ? '' : JSON.stringify(enhanced.validationIssues)
  );
  assert.strictEqual(enhanced.validationIssues.length, 0);

  // Runtime JSON Schema + parity package validation
  withTempPackageDir('processes', 'single-exchange.json', normalized, (dir) => {
    const report = validatePackageDir(dir);
    assert.strictEqual(
      report.ok,
      true,
      report.ok ? '' : JSON.stringify(report.issues)
    );
    assert.strictEqual(report.summary.issue_count, 0);
  });

  // JSON round-trip preserves 1-element array and validates cleanly
  const jsonText = entity.toJSONString();
  const parsedJson = JSON.parse(jsonText);
  assert.ok(Array.isArray(parsedJson.processDataSet.exchanges.exchange));
  assert.strictEqual(parsedJson.processDataSet.exchanges.exchange.length, 1);

  const fromJson = createProcessFromJSON(jsonText);
  const fromJsonEnhanced = fromJson.validateEnhanced();
  assert.strictEqual(
    fromJsonEnhanced.success,
    true,
    fromJsonEnhanced.success ? '' : JSON.stringify(fromJsonEnhanced.validationIssues)
  );

  // XML round-trip emits exactly one <exchange> and parses back into a 1-element array
  const roundtripXml = datasetToXml(normalized);
  assert.strictEqual((roundtripXml.match(/<exchange\b/g) ?? []).length, 1);

  const reparsed = datasetFromXml(roundtripXml);
  assert.ok(Array.isArray(reparsed.processDataSet.exchanges.exchange));
  assert.strictEqual(reparsed.processDataSet.exchanges.exchange.length, 1);
  assert.strictEqual(reparsed.processDataSet.exchanges.exchange[0]['@dataSetInternalID'], '1');
  assert.strictEqual(reparsed.processDataSet.exchanges.exchange[0].meanAmount, '1');
  assert.strictEqual(reparsed.processDataSet.exchanges.exchange[0].resultingAmount, '1');

  const reparsedNormalized = coerceXmlProcessNumerics(reparsed);
  const reparsedZod = ProcessSchema.safeParse(reparsedNormalized);
  assert.strictEqual(
    reparsedZod.success,
    true,
    reparsedZod.success ? '' : JSON.stringify(reparsedZod.error.issues)
  );
});

test('golden LifeCycleModel validates, serializes, and parses while preserving exact lifeCycleModelDataSet casing', () => {
  const rawJsonText = fs.readFileSync(GOLDEN_LIFE_CYCLE_MODEL_JSON_PATH, 'utf8');
  const goldenPayload = JSON.parse(rawJsonText);

  assert.deepStrictEqual(Object.keys(goldenPayload), ['lifeCycleModelDataSet']);
  assert.strictEqual('lifecycleModelDataSet' in goldenPayload, false);

  // Direct Zod schema validation
  const zodResult = LifeCycleModelSchema.safeParse(goldenPayload);
  assert.strictEqual(
    zodResult.success,
    true,
    zodResult.success ? '' : JSON.stringify(zodResult.error.issues)
  );

  // Entity factory + validateEnhanced()
  const model = createLifeCycleModelFromJSON(rawJsonText);
  const enhanced = model.validateEnhanced();
  assert.strictEqual(
    enhanced.success,
    true,
    enhanced.success ? '' : JSON.stringify(enhanced.validationIssues)
  );
  assert.strictEqual(enhanced.validationIssues.length, 0);

  // Runtime JSON Schema + parity classification validation
  assert.deepStrictEqual(
    collectClassificationIssues(goldenPayload, 'lifecyclemodels', 'golden.json'),
    []
  );
  withTempPackageDir('lifecyclemodels', 'golden.json', goldenPayload, (dir) => {
    const report = validatePackageDir(dir);
    assert.strictEqual(
      report.ok,
      true,
      report.ok ? '' : JSON.stringify(report.issues)
    );
    assert.strictEqual(report.summary.issue_count, 0);
  });

  // Serialized JSON preserves exact camelCase/PascalCase keys and never emits wrong casing
  const serializedObject = model.toJSON();
  assert.deepStrictEqual(Object.keys(serializedObject), ['lifeCycleModelDataSet']);
  assert.strictEqual('lifecycleModelDataSet' in serializedObject, false);

  const serializedJson = model.toJSONString();
  assert.ok(serializedJson.includes('"lifeCycleModelDataSet"'));
  assert.ok(serializedJson.includes('"lifeCycleModelInformation"'));
  assert.strictEqual(serializedJson.includes('lifecycleModelDataSet'), false);
  assert.strictEqual(serializedJson.includes('lifecycleModelInformation'), false);

  const reparsedJson = JSON.parse(serializedJson);
  const allKeys = collectKeys(reparsedJson);
  for (const expectedKey of REQUIRED_LCM_CAMEL_KEYS) {
    assert.ok(allKeys.has(expectedKey), `Missing expected key: ${expectedKey}`);
  }
  assert.strictEqual(allKeys.has('lifecycleModelDataSet'), false);
  assert.strictEqual(allKeys.has('lifecycleModelInformation'), false);

  // JSON round-trip re-parses and validates cleanly
  const reloadedFromJson = createLifeCycleModelFromJSON(serializedJson);
  const reloadedEnhanced = reloadedFromJson.validateEnhanced();
  assert.strictEqual(
    reloadedEnhanced.success,
    true,
    reloadedEnhanced.success ? '' : JSON.stringify(reloadedEnhanced.validationIssues)
  );

  // XML round-trip preserves exact <lifeCycleModelDataSet> / <lifeCycleModelInformation> tags
  const xmlOutput = datasetToXml(goldenPayload);
  assert.ok(xmlOutput.includes('<lifeCycleModelDataSet '));
  assert.ok(xmlOutput.includes('<lifeCycleModelInformation>'));
  assert.strictEqual(xmlOutput.includes('lifecycleModelDataSet'), false);
  assert.strictEqual(xmlOutput.includes('lifecycleModelInformation'), false);

  const parsedFromXml = datasetFromXml(xmlOutput);
  assert.deepStrictEqual(Object.keys(parsedFromXml), ['lifeCycleModelDataSet']);
  assert.ok('lifeCycleModelInformation' in parsedFromXml.lifeCycleModelDataSet);
  assert.strictEqual('lifecycleModelInformation' in parsedFromXml.lifeCycleModelDataSet, false);

  const coercedFromXml = coerceXmlLifeCycleModelNumerics(parsedFromXml);
  const xmlZod = LifeCycleModelSchema.safeParse(coercedFromXml);
  assert.strictEqual(
    xmlZod.success,
    true,
    xmlZod.success ? '' : JSON.stringify(xmlZod.error.issues)
  );

  const xmlModel = createLifeCycleModel(coercedFromXml);
  const xmlEnhanced = xmlModel.validateEnhanced();
  assert.strictEqual(
    xmlEnhanced.success,
    true,
    xmlEnhanced.success ? '' : JSON.stringify(xmlEnhanced.validationIssues)
  );
});

test('LifeCycleModel rejects misspelled lifecycleModelDataSet root key across Zod and runtime JSON Schema', () => {
  const goldenPayload = JSON.parse(
    fs.readFileSync(GOLDEN_LIFE_CYCLE_MODEL_JSON_PATH, 'utf8')
  );
  const wrongCasePayload = {
    lifecycleModelDataSet: structuredClone(goldenPayload.lifeCycleModelDataSet),
  };

  const zodResult = LifeCycleModelSchema.safeParse(wrongCasePayload);
  assert.strictEqual(zodResult.success, false);

  const enhanced = createLifeCycleModel(structuredClone(wrongCasePayload)).validateEnhanced();
  assert.strictEqual(enhanced.success, false);

  withTempPackageDir('lifecyclemodels', 'wrong-case.json', wrongCasePayload, (dir) => {
    const report = validatePackageDir(dir);
    assert.strictEqual(report.ok, false);
    assert.ok(
      report.issues.some(
        (issue) =>
          issue.issue_code === 'schema_error' &&
          issue.context?.argument === 'lifeCycleModelDataSet'
      ),
      JSON.stringify(report.issues)
    );
  });
});

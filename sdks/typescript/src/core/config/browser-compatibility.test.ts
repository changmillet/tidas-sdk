import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { describe, it } from 'node:test';
import { createContact } from '../factories';
import { loadConfigFromEnvironment } from './GlobalConfig';
import { generateDiffHTML, generateDiffSummary } from '../../utils/diff-core';

const NODE_BUILTINS = new Set([
  'fs',
  'node:fs',
  'fs/promises',
  'node:fs/promises',
  'path',
  'node:path',
  'os',
  'node:os',
  'child_process',
  'node:child_process',
  'util',
  'node:util',
]);

function collectStaticImportSpecifiers(source: string): string[] {
  const specifiers: string[] = [];
  const staticImportRe =
    /\b(?:import|export)\s+(?:[^'"]*?\s+from\s+)?['"]([^'"]+)['"]/g;
  for (const match of source.matchAll(staticImportRe)) {
    if (match[1]) {
      specifiers.push(match[1]);
    }
  }
  return specifiers;
}

function resolveLocalModule(fromFile: string, specifier: string): string | null {
  if (!specifier.startsWith('.')) {
    return null;
  }
  const base = path.resolve(path.dirname(fromFile), specifier);
  const candidates = [
    `${base}.ts`,
    `${base}.json`,
    path.join(base, 'index.ts'),
    base,
  ];
  return candidates.find((candidate) => fs.existsSync(candidate)) ?? null;
}

describe('browser compatibility for core entrypoint and deep validation', () => {
  it('does not throw ReferenceError when globalThis.process is undefined during default deep validation failure', () => {
    const descriptor = Object.getOwnPropertyDescriptor(globalThis, 'process');
    Object.defineProperty(globalThis, 'process', {
      value: undefined,
      configurable: true,
      writable: true,
    });

    try {
      const contact = createContact({
        contactDataSet: {
          contactInformation: {
            dataSetInformation: {
              'common:UUID': 'not-a-uuid',
              'common:shortName': [{ '@xml:lang': 'en', '#text': '中文非法' }],
            },
          },
        } as any,
      });

      const result = contact.validateEnhanced();
      assert.strictEqual(result.success, false);
      assert.ok(result.validationIssues.length > 0);
      assert.doesNotThrow(() => loadConfigFromEnvironment());
    } finally {
      if (descriptor) {
        Object.defineProperty(globalThis, 'process', descriptor);
      }
    }
  });

  it('keeps the core module graph and diff.ts free of static Node fs/path imports', () => {
    const coreEntry = path.resolve(__dirname, '../index.ts');
    const visited = new Set<string>();
    const queue = [coreEntry];
    const forbiddenImports: Array<{ file: string; specifier: string }> = [];

    while (queue.length > 0) {
      const current = queue.shift()!;
      if (visited.has(current)) {
        continue;
      }
      visited.add(current);
      if (!current.endsWith('.ts')) {
        continue;
      }

      const content = fs.readFileSync(current, 'utf8');
      for (const specifier of collectStaticImportSpecifiers(content)) {
        if (NODE_BUILTINS.has(specifier)) {
          forbiddenImports.push({ file: current, specifier });
          continue;
        }
        const resolved = resolveLocalModule(current, specifier);
        if (resolved && !visited.has(resolved)) {
          queue.push(resolved);
        }
      }
    }

    assert.deepStrictEqual(forbiddenImports, []);

    const diffPath = path.resolve(__dirname, '../../utils/diff.ts');
    const diffSpecifiers = collectStaticImportSpecifiers(
      fs.readFileSync(diffPath, 'utf8')
    );
    assert.deepStrictEqual(
      diffSpecifiers.filter((specifier) => NODE_BUILTINS.has(specifier)),
      []
    );
  });

  it('generates diff HTML and diff summaries cleanly without Node dependencies', () => {
    const original = {
      name: { text: 'Old' },
      items: ['a'],
      unchanged: true,
    };
    const improved = {
      name: { text: 'New' },
      items: ['a', 'b'],
      unchanged: true,
    };

    const html = generateDiffHTML(original, improved);
    assert.ok(html.includes('<!DOCTYPE html>'));
    assert.ok(html.includes('Old'));
    assert.ok(html.includes('New'));

    const fullSummary = generateDiffSummary(original, improved);
    assert.ok(fullSummary.includes('name.text'));
    assert.ok(fullSummary.includes('items'));
    assert.ok(!fullSummary.includes('unchanged'));

    const focusedSummary = generateDiffSummary(original, improved, [
      'name.text',
      'missing.path',
    ]);
    assert.ok(focusedSummary.includes('name.text'));
    assert.ok(!focusedSummary.includes('missing.path'));

    const primitiveSummary = generateDiffSummary('before', 'after');
    assert.ok(primitiveSummary.includes('root'));
  });
});

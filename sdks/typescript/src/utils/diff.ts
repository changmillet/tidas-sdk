import { generateDiffHTML, generateDiffSummary } from './diff-core';

export { generateDiffHTML, generateDiffSummary };

/**
 * Save diff HTML to a file (Node.js environment)
 *
 * @param original - Original JSON object
 * @param improved - Improved/modified JSON object
 * @param outputPath - Path where to save the HTML file
 * @param _options - Optional configuration
 */
export async function saveDiffToFile(
  original: any,
  improved: any,
  outputPath: string,
  _options?: {
    title?: string;
    description?: string;
    theme?: 'light' | 'dark';
  }
): Promise<void> {
  const { writeFile } = await import('node:fs/promises');
  const html = generateDiffHTML(original, improved);
  await writeFile(outputPath, html, 'utf-8');
  console.log(`Diff viewer saved to: ${outputPath}`);
}

/**
 * Open diff viewer in browser (Node.js environment)
 */
export async function openDiffInBrowser(
  original: any,
  improved: any,
  options?: {
    title?: string;
    description?: string;
    theme?: 'light' | 'dark';
  }
): Promise<void> {
  const { exec } = await import('node:child_process');
  const path = await import('node:path');
  const { promisify } = await import('node:util');
  const execAsync = promisify(exec);

  // Create temp file
  const tempDir = await import('node:os').then((os) => os.tmpdir());
  const tempFile = path.join(tempDir, `diff-viewer-${Date.now()}.html`);

  // Save HTML to temp file
  await saveDiffToFile(original, improved, tempFile, options);

  // Open in default browser
  const platform = process.platform;
  const command =
    platform === 'darwin'
      ? 'open'
      : platform === 'win32'
        ? 'start'
        : 'xdg-open';

  try {
    await execAsync(`${command} "${tempFile}"`);
    console.log('Diff viewer opened in browser');
  } catch (error) {
    console.error('Failed to open browser:', error);
    console.log(`Please open manually: ${tempFile}`);
  }
}

export default {
  generateDiffHTML,
  saveDiffToFile,
  generateDiffSummary,
  openDiffInBrowser,
};

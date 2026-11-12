import assert from 'node:assert/strict';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

assert.ok(process.argv[2], '需要提供包含Mermaid、MarkdownIt及JSDOM的package.json路径');
const require = createRequire(pathToFileURL(resolve(process.argv[2])));
const MarkdownIt = require('markdown-it');
const { JSDOM } = require('jsdom');
const dom = new JSDOM('');
globalThis.window = dom.window;
globalThis.document = dom.window.document;
const { default: mermaid } = await import(pathToFileURL(require.resolve('mermaid')).href);
mermaid.initialize({ startOnLoad: false, securityLevel: 'strict' });
const counts = {};
for (const name of ['PRD.md', 'HLD.md', 'LLD-DATA.md', 'LLD-BACK.md', 'LLD-AGENT.md', 'LLD-FRONT.md']) {
  const source = await readFile(new URL(name, import.meta.url), 'utf8');
  const diagrams = new MarkdownIt().parse(source, {}).filter(token => token.type === 'fence' && token.info === 'mermaid');
  for (const diagram of diagrams) assert.ok((await mermaid.parse(diagram.content)).diagramType, name);
  counts[name] = diagrams.length;
}
const result = { status: 'PASS', capability: 'DESIGN', diagrams: counts, total: Object.values(counts).reduce((sum, count) => sum + count, 0), rendering: 'NOT_RUN' };
const output = new URL('../.research_work/lld-validation/', import.meta.url);
await mkdir(output, { recursive: true });
await writeFile(new URL('mermaid-result.json', output), JSON.stringify(result, null, 2) + '\n');
console.log(JSON.stringify(result, null, 2));

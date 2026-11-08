import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import fs from 'node:fs/promises';

const root=path.dirname(fileURLToPath(import.meta.url));
const modules=path.resolve(root,'../../../.ui-work/browser/node_modules');
const require=createRequire(path.join(modules,'esbuild/package.json'));
const esbuild=require('esbuild');
await esbuild.build({entryPoints:[path.join(root,'editor-runtime.js')],bundle:true,format:'iife',globalName:'SenlyEditors',outfile:path.join(root,'assets/vendor/editors.js'),nodePaths:[modules],inject:[path.join(root,'browser-runtime.js')],minify:true,legalComments:'eof',define:{'process.env.NODE_ENV':'"production"'}});
for(const [name,license] of [['quill','LICENSE'],['@logicflow/core','LICENSE'],['codemirror','LICENSE'],['markdown-it','LICENSE'],['markdown-it-wikilinks','LICENSE'],['dompurify','LICENSE'],['yaml','LICENSE'],['swagger-ui-dist','LICENSE'],['ajv','LICENSE'],['util','LICENSE'],['process','LICENSE']])await fs.copyFile(path.join(modules,name,license),path.join(root,'assets/vendor',name.replaceAll('/','-')+'-LICENSE'));
await fs.copyFile(path.join(modules,'swagger-ui-dist/swagger-ui-es-bundle.js.LICENSE.txt'),path.join(root,'assets/vendor/swagger-dependencies-LICENSE.txt'));
console.log('编辑器资源已构建');

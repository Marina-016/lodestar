import {build} from 'esbuild';
import {readFile,writeFile} from 'node:fs/promises';

await build({stdin:{contents:"export {default as katex} from 'katex';",resolveDir:process.cwd()},
  outfile:'lodestar/web/static/math.bundle.mjs',bundle:true,format:'esm',platform:'browser',
  target:['es2022'],minify:true,legalComments:'none'});
const pkg=JSON.parse(await readFile('node_modules/katex/package.json','utf8'));
const license=await readFile('node_modules/katex/LICENSE','utf8');
await writeFile('lodestar/web/static/math-notices.txt',`KaTeX ${pkg.version} — bundled math renderer\n\n${license}`);

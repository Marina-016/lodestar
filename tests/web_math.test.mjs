import test from 'node:test';
import assert from 'node:assert/strict';
import {markdown,linkedUrls} from '../lodestar/web/static/markdown.mjs';

test('the reported cases formula renders as native math with subscripts and three rows',()=>{
  const tex=String.raw`$$T\_{cold}(D_e) = \begin{cases} 0, & D_e < D\_{cold} \\\ 0.5, & D\_{cold} \le D_e < 2D\_{cold} \\\ 1, & D_e \ge 2D\_{cold} \end{cases}$$`;
  const html=markdown(tex);
  assert.ok(html.includes('<math')&&html.includes('<mtable'));
  assert.equal((html.match(/<mtr>/g)||[]).length,3);
  assert.ok(html.includes('<msub><mi>T</mi>'));
  assert.ok(!html.includes('math-source'));
});
test('inline and multiline delimiters work in prose, lists and quoted answers',()=>{
  for(const text of [String.raw`代价 $x_i^2$`,String.raw`代价 \(x_i^2\)`,String.raw`1. $x_i$`,String.raw`> $$x_i$$`])
    assert.ok(markdown(text).includes('<math'),text);
  assert.ok(markdown('$$\n\\frac{1}{2}\n$$').includes('<mfrac>'));
  assert.ok(markdown('\\[\nx^2\n\\]').includes('math-display'));
});
test('math never consumes code examples, currency or URL identity',()=>{
  assert.ok(!markdown('`$x$`\n\n```tex\n$$x$$\n```').includes('<math'));
  assert.ok(!markdown('价格 $5 和 $10，转义 \\$x$').includes('<math'));
  assert.deepEqual(linkedUrls('https://example.com/$file$'),['https://example.com/$file$']);
  assert.deepEqual(linkedUrls(String.raw`$\text{https://example.com}$`),[]);
});
test('partial formulas stay pending until closed; broken input cannot break an answer',()=>{
  assert.ok(markdown('$$\\frac{').includes('math-pending'));
  assert.ok(markdown('$$\\frac{1}{2}$$').includes('<mfrac>'));
  const broken=markdown(String.raw`前文 $\notACommand{<img src=x>}$ 后文`);
  assert.ok(broken.includes('后文')&&!broken.includes('<img'));
});
test('formulas cannot fetch resources, inject markup or leak macros across answers',()=>{
  const html=markdown(String.raw`$\href{javascript:alert(1)}{x}$ $\includegraphics{https://evil.test/x}$ $\htmlClass{bad}{x}$`);
  assert.ok(!html.includes('<a ')&&!html.includes('<img')&&!html.includes('class="bad"'));
  markdown(String.raw`$\gdef\privateMacro{x}\privateMacro$`);
  assert.ok(markdown(String.raw`$\privateMacro$`).includes('math-source'));
  assert.ok(markdown(String.raw`$\def\loop{\loop}\loop$`).includes('math-source'));
});
test('escaped underscores in literal text are not silently changed into subscripts',()=>{
  const html=markdown(String.raw`$\text{file\_{name}} + D\_{cold}$`);
  assert.ok(html.includes('file_'));
  assert.ok(html.includes('<msub><mi>D</mi>'));
});

test('formula-like link labels stay literal and cannot alter link attributes',()=>{
  const html=markdown('[词语 $x_i$](https://example.com)');
  assert.ok(!html.includes('<math'));
  assert.ok(html.includes('href="https://example.com/"'));
  assert.deepEqual(linkedUrls('[词语 $x_i$](https://example.com)'),['https://example.com/']);
});

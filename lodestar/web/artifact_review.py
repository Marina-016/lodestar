"""Checks we can actually perform on saved bytes, separate from visual QA."""
import csv
import io
import json
import re


def inspect(row, raw):
    from lodestar.web import html_design, local_artifacts
    kind = row['kind']
    checks = [{'code':'saved_snapshot','label':'文件完整性','status':'passed'}]
    warnings = []
    if kind == 'html':
        review = html_design.review(raw.decode('utf-8'))
        warnings = review['warnings']
        checks.append({'code':'html_source','label':'HTML 结构与离线资源', 'status':'attention' if warnings else 'passed'})
    elif kind == 'docx':
        text = local_artifacts.read_docx(raw)
        checks.append({'code':'word_readable','label':'Word 文档可解析','status':'passed' if text.strip() else 'attention'})
        if not text.strip():
            warnings.append({'code':'empty_document','message':'Word 文档没有可读取的正文。'})
    elif kind == 'json':
        json.loads(raw.decode('utf-8'))
        checks.append({'code':'json_parse','label':'JSON 格式','status':'passed'})
    elif kind == 'csv':
        rows = list(csv.reader(io.StringIO(raw.decode('utf-8'))))
        varied = bool(rows) and any(len(row) != len(rows[0]) for row in rows if row)
        checks.append({'code':'csv_shape','label':'CSV 列数一致','status':'attention' if varied else 'passed'})
        if varied:
            warnings.append({'code':'csv_columns','message':'CSV 各行列数不同，请核对数据。'})
    else:
        text = raw.decode('utf-8')
        if not text.strip():
            warnings.append({'code':'empty_document','message':'文件没有正文。'})
        if kind == 'md' and len(re.findall(r'^\s*```', text, re.M)) % 2:
            warnings.append({'code':'unclosed_code','message':'Markdown 代码块未闭合。'})
    return {'method':'saved_bytes_and_static_source','checks':checks,'warnings':warnings,
            'status':'attention' if warnings else 'checked',
            'unverified':['内容准确性','视觉排版','交互行为'] if kind in ('html','docx') else ['内容准确性'],
            'note':'已检查保存文件与可解析结构；这不是浏览器、Word 排版或事实验收。'}

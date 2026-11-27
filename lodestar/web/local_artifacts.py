"""Portable text/HTML/Word artifacts; immutable downloads and isolated HTML views."""
import html,io,json,re,uuid,zipfile
from pathlib import Path
from lodestar.web import local_files as files,html_design

FORMATS={'md':('text/markdown; charset=utf-8','.md'),'html':('text/html; charset=utf-8','.html'),
         'docx':('application/vnd.openxmlformats-officedocument.wordprocessingml.document','.docx'),
         'txt':('text/plain; charset=utf-8','.txt'),'json':('application/json; charset=utf-8','.json'),'csv':('text/csv; charset=utf-8','.csv')}
def read_docx(data):
    from docx import Document
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            if len(package.infolist())>1000 or sum(f.file_size for f in package.infolist())>20000000:raise ValueError('Word 文档内容过大')
        doc=Document(io.BytesIO(data));parts=[p.text for p in doc.paragraphs]
        for table in doc.tables:parts.extend(' | '.join(c.text for c in row.cells) for row in table.rows)
        return '\n'.join(parts)[:100000]
    except Exception as exc:
        raise ValueError('无法读取这个 Word 文档，请检查文件是否完整、未加密且内容在限制内') from None

def inline(paragraph,text):
    for part in re.split(r'(\*\*[^*]+\*\*|`[^`]+`)',text):
        if not part:continue
        run=paragraph.add_run(part[2:-2] if part.startswith('**') and part.endswith('**') else part[1:-1] if part.startswith('`') and part.endswith('`') else part)
        if part.startswith('**') and part.endswith('**'):run.bold=True
        elif part.startswith('`') and part.endswith('`'):run.font.name='Consolas'
def build_docx(title,content):
    from docx import Document
    from docx.shared import Inches,Pt,RGBColor
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    doc=Document();section=doc.sections[0];section.page_width=Inches(8.5);section.page_height=Inches(11)
    section.top_margin=section.bottom_margin=Inches(.8);section.left_margin=section.right_margin=Inches(.9)
    for name in ('Normal','Title','Heading 1','Heading 2','Heading 3','List Bullet','List Number'):
        style=doc.styles[name];style.font.name='Arial';style.font.color.rgb=RGBColor(0,0,0)
        style._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'Microsoft YaHei')
        style.paragraph_format.space_after=Pt(8)
    doc.styles['Normal'].font.size=Pt(11);doc.styles['Normal'].paragraph_format.line_spacing=1.15
    doc.styles['Title'].font.size=Pt(23);doc.styles['Title'].paragraph_format.space_after=Pt(14)
    doc.styles['Heading 1'].font.size=Pt(16);doc.styles['Heading 2'].font.size=Pt(13)
    doc.add_paragraph(title,style='Title')
    lines=content.splitlines();i=0;code=False
    while i<len(lines):
        line=lines[i];i+=1
        if line.strip().startswith('```'):code=not code;continue
        if code:
            p=doc.add_paragraph();p.paragraph_format.space_after=Pt(0);r=p.add_run(line);r.font.name='Consolas';r.font.size=Pt(10)
            continue
        if not line.strip():continue
        heading=re.match(r'^(#{1,6})\s+(.+)$',line)
        if heading:
            if heading[2].strip()==title.strip() and len(doc.paragraphs)==1:continue
            p=doc.add_paragraph(style='Heading '+str(min(len(heading[1]),3)));inline(p,heading[2]);continue
        if i<len(lines) and '|' in line and re.fullmatch(r'\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*',lines[i]):
            rows=[[s.strip() for s in line.strip().strip('|').split('|')]];i+=1
            while i<len(lines) and '|' in lines[i] and lines[i].strip():
                rows.append([s.strip() for s in lines[i].strip().strip('|').split('|')]);i+=1
                if len(rows)>200:raise ValueError('Word 表格超过 200 行')
            columns=len(rows[0])
            if columns>12 or any(len(r)!=columns for r in rows):raise ValueError('Word 表格列数不一致或超过 12 列')
            table=doc.add_table(rows=1,cols=columns);table.style='Table Grid';table.autofit=False
            weights=[max(6,min(28,max(len(r[c]) for r in rows))) for c in range(columns)];total=sum(weights)
            for c,column in enumerate(table.columns):column.width=Inches(6.7*weights[c]/total)
            header=OxmlElement('w:tblHeader');table.rows[0]._tr.get_or_add_trPr().append(header)
            for n,row in enumerate(rows):
                cells=table.rows[0].cells if n==0 else table.add_row().cells
                for c,text in enumerate(row):
                    cells[c].width=Inches(6.7*weights[c]/total);p=cells[c].paragraphs[0];inline(p,text)
                    for run in p.runs:run.font.size=Pt(10.5);run.bold=n==0 or run.bold
            doc.add_paragraph();continue
        bullet=re.match(r'^\s*[-*+]\s+(.+)$',line);number=re.match(r'^\s*\d+[.)]\s+(.+)$',line)
        p=doc.add_paragraph(style='List Bullet' if bullet else 'List Number' if number else 'Normal')
        inline(p,bullet[1] if bullet else number[1] if number else line)
    footer=section.footer.paragraphs[0];footer.alignment=2
    field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');footer._p.append(field)
    out=io.BytesIO();doc.save(out);return out.getvalue()
def generate(ws,item_id,data,*,run_id=None,background=False):
    kind=data.get('format','md');name=data.get('name','');content=data.get('content');title=data.get('title','') or Path(name).stem
    if kind not in FORMATS or not isinstance(name,str) or not 1<=len(name)<=120 or '/' in name or '\\' in name:raise ValueError('请选择支持的格式和文件名')
    if not isinstance(content,str) or '\0' in content or len(content.encode('utf-8'))>200000 or not isinstance(title,str) or len(title)>180:raise ValueError('产物文字过长')
    if not content.strip():raise ValueError('产物正文不能为空')
    extension=FORMATS[kind][1]
    if not name.lower().endswith(extension):name+=extension
    files.relative(name)
    if kind=='docx':raw=build_docx(title,content)
    elif kind=='json':raw=(json.dumps(json.loads(content),ensure_ascii=False,indent=2)+'\n').encode('utf-8')
    elif kind=='html':
        text=content if re.search(r'<(?:!doctype|html|body|head|div|main|section|h1|p|script)\b',content,re.I) else '<pre>'+html.escape(content)+'</pre>'
        if not re.search(r'<html\b',text,re.I):text='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+html.escape(title)+'</title><body>'+text+'</body></html>'
        html_review=html_design.review(text)
        raw=text.encode('utf-8')
    else:raw=content.encode('utf-8')
    work=files.info(ws,item_id)
    connected=work and work['mode']=='write' and not background
    root=Path(work['root']) if connected else files.managed_output(ws,item_id)
    prefix='artifacts/' if connected else '';path=prefix+name;number=1
    while files.target(root,path).exists():
        number+=1;path=prefix+Path(name).stem+'-'+str(number)+extension
        if number>1000:raise ValueError('同名文件过多，请换一个文件名')
    aid=uuid.uuid4().hex;snapshot=files.private_dir(ws,'artifacts')/(aid+extension)
    snapshot.write_bytes(raw)
    try:
        effect=files.write(ws,item_id,path,raw,binary=True,root_override=root,run_id=run_id)
        ws.conn.execute('INSERT INTO local_artifacts(id,item_id,run_id,name,kind,path,snapshot,digest,size,change_id,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
            (aid,item_id,run_id,Path(path).name,kind,path,str(snapshot),files.digest(raw),len(raw),effect.get('id'),files.now()));ws.conn.commit()
    except Exception:
        snapshot.unlink(missing_ok=True);raise
    result = {'id':aid,'name':Path(path).name,'format':kind,'path':path,'size':len(raw),'digest':files.digest(raw),'applied':True,
        'download_url':'/api/local-artifact?id='+aid,'preview_url':'/local-preview?id='+aid,'change_id':effect.get('id')}
    if kind == 'html': result['html_review'] = html_review
    from lodestar.web import artifact_review
    result['quality_review'] = artifact_review.inspect({'kind':kind},raw)
    return result
def get(ws,aid):
    row=ws.conn.execute("SELECT a.* FROM local_artifacts a JOIN web_items i ON i.id=a.item_id WHERE a.id=? AND i.owner='local' AND a.status='ready'",(aid,)).fetchone()
    if not row:raise LookupError('产物不存在或已撤销')
    row=dict(row);snapshot=Path(row['snapshot']);base=(ws.config.workspace_dir/'local-work'/'artifacts').resolve()
    if not snapshot.resolve().is_relative_to(base) or not snapshot.is_file() or snapshot.is_symlink():raise LookupError('产物文件不存在')
    raw=files.read_bytes(snapshot,2000000)
    if files.digest(raw)!=row['digest']:raise ValueError('产物快照已变化，未提供下载')
    return row,raw

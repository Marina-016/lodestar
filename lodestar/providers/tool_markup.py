"""Detect leaked tool syntax without interpreting text as executable calls."""
import re

MARKER='<dots_function_call>'
START=re.compile(r'(?m)^[ \t]*<dots_function_call>\s*(?:[\{\[]|<(?=[A-Za-z_/])|invoke(?:\s|=|>)|parameter\b)')
HEADER=re.compile(r'(?m)^[ \t]*<dots_function_call>')

def outside_fences(text):
    lines=[];fence=None
    for line in text.splitlines(keepends=True):
        match=re.match(r'^ {0,3}(`{3,}|~{3,})',line)
        was_inside=fence is not None
        if match:
            token=match[1]
            if fence is None:fence=token
            elif token[0]==fence[0] and len(token)>=len(fence):fence=None
        lines.append(re.sub(r'[^\r\n]',' ',line) if was_inside or match else line)
    return ''.join(lines)

class ToolMarkupGuard:
    """Hold an incomplete marker across SSE chunks; quoted code remains text."""
    def __init__(self):
        self.raw='';self.emitted=0;self.invalid=False;self.visible=''

    def feed(self,text='',*,final=False):
        self.raw+=text
        masked=outside_fences(self.raw)
        pending=next((m for m in HEADER.finditer(masked)
            if any(token.startswith(masked[m.end():].lstrip()) for token in ('{','[','<','invoke','parameter'))),None)
        line_marker=re.search(r'(?m)^[ \t]*<dots_function_call>[ \t]*\r?\n',masked)
        found=START.search(masked) or line_marker or (pending if final else None)
        self.invalid=bool(found)
        end=found.start() if found else len(self.raw)
        if not found and not final:
            if pending:end=pending.start()
            else:
                start=masked.rfind('\n')+1;tail=masked[start:];candidate=tail.lstrip(' \t')
                if candidate and MARKER.startswith(candidate):end=start
        self.visible=self.raw[:end]
        chunk=self.visible[self.emitted:]
        self.emitted=len(self.visible)
        return chunk

"""A child waits until its parent has attached process-tree cleanup controls."""
import json,os,subprocess,sys

def main():
    line=sys.stdin.readline()
    if not line:return 125
    data=json.loads(line)
    if data.get('start') is not True:return 125
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8',errors='replace')
    if os.name=='nt':
        shell=os.path.join(os.environ['SystemRoot'],'System32','WindowsPowerShell','v1.0','powershell.exe')
        prefix='[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new(); $OutputEncoding = [Console]::OutputEncoding; '
        args=[shell,'-NoLogo','-NoProfile','-NonInteractive','-Command',prefix+data['command']]
    else:args=['/bin/sh','-c',data['command']]
    return subprocess.call(args,stdin=subprocess.DEVNULL,stdout=sys.stdout,stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))

if __name__=='__main__':sys.exit(main())

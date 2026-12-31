"""Print optional, project-scoped guidance or exercise the same CLI on a disposable project."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def guidance():
    # This output is for local review. Never copy a developer's absolute path into release docs.
    launcher = (ROOT / 'LocalWorkflow.cmd').as_posix().replace("'", "''")
    return f"""## LocalWorkflow (optional)

For code searches in this project, set $lw = '{launcher}' in PowerShell.
Check the current revision with & $lw brief . then search with & $lw find . SYMBOL.
Verify important results against the source. If a tool is absent, use ordinary local tools.
For long, non-sensitive checks already authorised for this project, use
& $lw run --tokens -- PROGRAM ARGUMENTS
Recover omitted lines with & $lw recall ID --match TEXT. Keep exact, interactive or
sensitive output off this path. Never pass secrets, stack filters or start a second agent."""


def check():
    # Use an isolated copy of the actual CLI. No edits to a user's index, instructions or session.
    import shutil
    with tempfile.TemporaryDirectory(prefix='lw-guide-') as name:
        base = Path(name)
        tool = base / 'tool'
        tool.mkdir()
        for path in ROOT.glob('*.py'):
            if not path.name.startswith('test_'):
                shutil.copyfile(path, tool / path.name)
        for file in ('settings.example.json', 'profiles.example.json'):
            shutil.copyfile(ROOT / file, tool / file)
        if (ROOT / 'activation/lw5.dll').is_file():
            (tool / 'activation').mkdir()
            shutil.copyfile(ROOT / 'activation/lw5.dll', tool / 'activation/lw5.dll')
        project = base / 'Example Cart'
        project.mkdir()
        (project / 'cart.py').write_text('def delivery_total(price, fee):\n    return price + fee\n', encoding='utf-8')
        env = dict(os.environ, LW_INTERNAL_BENCH='1', PYTHONUTF8='1')

        def call(*args):
            job = subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(tool / 'flow.py'), *args],
                                 env=env, cwd=project, capture_output=True, timeout=30)
            if job.returncode:
                raise RuntimeError(f'The {args[0]} check failed ({job.returncode}).')
            return job.stdout.decode('utf-8').replace('\r\n','\n').strip()

        revision = call('brief', '.')
        result = call('find', '.', 'delivery_total')
        if 'cart.py' not in result or 'delivery_total' not in result:
            raise RuntimeError('The indexed example did not resolve.')
        print('PowerShell example in a temporary project')
        print('> & $lw brief .\n'+revision.splitlines()[0])
        print('> & $lw find . delivery_total\n'+result)
        print('> & $lw demo\n'+call('demo'))


def cli(argv):
    parser = argparse.ArgumentParser(prog='flow.py codex', description=__doc__)
    parser.add_argument('--check', action='store_true', help='Exercise the local commands in isolation')
    if parser.parse_args(argv).check:
        check()
    else:
        print(guidance())
    return 0

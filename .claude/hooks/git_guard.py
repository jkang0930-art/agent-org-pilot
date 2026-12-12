# Worker git guard (PRJ-003 Phase 2B, canonical copy in C:\Users\jkang\ClaudeWorkspace\worker-guard\).
# Claude Code PreToolUse hook for the Bash, PowerShell and Monitor tools (Monitor runs its command in the Bash
# tool's shell; review R2, I-1). For worker (subagent) calls only,
# it refuses command text that names git together with a ref-changing or configuration operation,
# or that contains a hook or configuration bypass. A call is a worker call if the hook input has an
# agent_id, or the hook's environment has WORKER_GIT_GUARD=1 (set when a background worker is launched;
# background sessions, claude --bg, carry no agent_id), or its cwd is not verifiably in a main checkout
# (a linked worktree, or git cannot tell). The Lead (no agent_id, no WORKER_GIT_GUARD=1, cwd in the main
# checkout) is never refused by this hook. Text matching is a prevention layer for recognized typed commands
# only: a program with neutral names, or typed text it does not recognize (quote splitting,
# variables, comments, abbreviations), passes it. It fails open: any exit other than 2 (Python
# missing, crash, timeout) lets the call run (see README.md, residual risks).
# For worker calls it also refuses typed GitHub CLI (gh) subcommands that publish or change
# repositories, workflows, secrets, aliases or credentials, gh api calls with a write method or a
# request body, and --show-token; read-only gh (view, list, status, diff, checks, api GET) passes.
# The same text-matching limits apply.
# Mode W (P2B-REV-1 Amendment 1): when a worker call would be refused and its cwd is a linked worktree
# whose own git dir holds the Lead-written marker file worker-mode-w ("<remote> <branch>"), the worker's
# git commit, the plain push of that branch to that remote, and gh pr create/comment for that branch
# pass, each only as a whole command that is one simple command (no $ ` ; & | < > ( ) { } @ and nothing
# outside printable ASCII and tab, anywhere); a commit with -n, a short option cluster containing n or a --no-v... option gets no exemption.
# Without a valid marker the guard works as before (mode K4).
# File tools (C3 option B, 2026-12-12): for worker calls of Edit, Write, NotebookEdit or MultiEdit, the target must
# resolve (links, junctions, .., case, slashes) inside the assigned worktree: the top level of CLAUDE_PROJECT_DIR (or,
# when unset, of the call's cwd), which must be a linked worktree. Any error, a missing path or another location
# refuses the call (fails closed). Shell writes are not covered (documented residual risk).
# Optional: set WORKER_GUARD_LOG to an absolute file path to append one JSON line per call.
import json, os, re, shlex, subprocess, sys, datetime

WRITE_OPS = ['commit', 'merge', 'push', 'rebase', 'reset', 'tag', 'update-ref', 'symbolic-ref',
             'cherry-pick', 'am', 'revert', 'stash', 'worktree', 'checkout', 'switch', 'branch',
             'fetch', 'pull', 'config', 'remote', 'notes', 'replace', 'filter-branch', 'gc',
             'pack-refs', 'reflog', 'init', 'clone', 'commit-tree', 'mktag', 'restore']
BYPASS = ['hookspath', 'git_config', 'git_dir', 'git_work_tree', 'git_index_file',
          'refs/heads', 'refs\\heads', '.git/hooks', '.git\\hooks', '--no-verify', 'worker-mode-w']
# Read-only forms removed before matching. Kept to fixed forms, the listing forms anchored to the end
# of a command, on purpose: removing option
# values (for example of --grep) would also remove commands nested inside them (review A6-R).
READ_ONLY_EXCEPTIONS = [r'\bbranch\s+--show-current\b',
                        r'\bgit\s+branch(\s+(--list|-a|--all|-v|-vv))*\s*(?=$|[;&|\n)])',
                        r'\bgit\s+tag(\s+(-l|--list))?\s*(?=$|[;&|\n)])',
                        r'\bgit\s+(stash|worktree)\s+list(\s+--porcelain)?\s*(?=$|[;&|\n)])']


def simple(cmd):
    # argv of a whole command that is one simple command, else None: mode W exempts only these (review GB4-01,
    # round 2). Beyond the shell metacharacters, "@" (PowerShell splatting) is refused, and so is any character
    # outside printable ASCII and tab (CR, newline, and separators PowerShell splits at but shlex keeps in a token:
    # VT, FF, NBSP, EM SPACE, U+2028, NEL; review GB4-17 round 3).
    if re.search(r'[$`;&|<>(){}@]', cmd) or re.search(r'[^\x20-\x7e\t]', cmd):
        return None
    try:
        return shlex.split(cmd)
    except ValueError:
        return None


def git_dirs(cwd):
    # (git dir, common dir) of cwd, or None when git cannot tell (no or bad cwd, missing folder, no repository).
    if not cwd:
        return None
    try:
        p = subprocess.run(['git', '-C', cwd, 'rev-parse', '--path-format=absolute', '--git-dir',
                            '--git-common-dir'], capture_output=True, text=True, timeout=5)
        gd, common = p.stdout.split('\n')[:2]
    except Exception:
        return None
    return None if p.returncode else (gd, common)


def worker_call(d, dirs):
    # GB4-08: agent_id; or WORKER_GIT_GUARD=1 in the hook's environment (background workers are launched with it,
    # and a model cannot change it); or, as fallback, a cwd not verifiably in a main checkout.
    return bool(d.get('agent_id')) or os.environ.get('WORKER_GIT_GUARD') == '1' or not dirs or dirs[0] != dirs[1]


def mode_w(dirs):
    # (remote, branch) from the marker in a linked worktree's own git dir; any failure means mode K4 (None).
    if not dirs or dirs[0] == dirs[1]:
        return None
    try:
        with open(os.path.join(dirs[0], 'worker-mode-w'), encoding='utf-8') as f:
            w = f.readline().split()
    except Exception:
        return None
    ok = len(w) == 2 and all(re.fullmatch(r'[A-Za-z0-9._/-]+', x) and x[0] != '-' for x in w)
    return tuple(w) if ok else None


def is_refused(cmd, w=None):
    low = cmd.lower()
    if w:  # mode W: exactly git push <remote> <branch>, or one git commit that skips no hook (review GB4-17)
        a, head = simple(cmd), cmd.lstrip(' \t')
        if a and head.startswith('git push') and a == ['git', 'push', w[0], w[1]]:
            return False, [], []
        if a and head.startswith('git commit') and a[:2] == ['git', 'commit'] and \
                not any(re.fullmatch(r'-[^-]*n.*', t) or t.startswith('--no-v') for t in a[2:]):
            return False, [], []  # the message and other arguments are not matched
    for pat in READ_ONLY_EXCEPTIONS:
        low = re.sub(pat, ' ', low)
    names_git = 'git' in low
    ops = [op for op in WRITE_OPS if re.search(r'(?<![\w-])' + re.escape(op) + r'(?![\w-])', low)]
    byp = [b for b in BYPASS if b in low]
    return (names_git and bool(ops)) or bool(byp), ops, byp


# GitHub CLI subcommands refused for workers, documented aliases included (`new`, `remove`).
# Read-only subcommands are not listed and pass.
GH_REFUSED = {
    'pr': {'create', 'new', 'merge', 'close', 'reopen', 'edit', 'comment', 'review', 'ready',
           'update-branch', 'revert', 'lock', 'unlock'},
    'issue': {'create', 'new', 'close', 'reopen', 'edit', 'comment', 'delete', 'transfer', 'develop',
              'lock', 'unlock', 'pin', 'unpin'},
    'release': {'create', 'new', 'delete', 'edit', 'upload', 'delete-asset'},
    'repo': {'create', 'new', 'delete', 'edit', 'fork', 'rename', 'archive', 'unarchive', 'sync',
             'set-default', 'deploy-key', 'autolink'},
    'workflow': {'run', 'enable', 'disable'},
    'run': {'rerun', 'cancel', 'delete'},
    'secret': {'set', 'delete', 'remove'},
    'variable': {'set', 'delete', 'remove'},
    'gist': {'create', 'new', 'edit', 'delete'},
    'label': {'create', 'edit', 'delete', 'clone'},
    'alias': {'set', 'import', 'delete'},
    'auth': {'login', 'logout', 'refresh', 'setup-git', 'token', 'switch'},
}
GH_API_WRITE = ('post', 'put', 'patch', 'delete')
GH_API_BODY = ('-f', '--field', '--raw-field', '--input')


def w_pr_ok(seg, w):
    # Mode W: gh pr create/new with no --head or --head <assigned branch>, or gh pr comment with no selector or
    # the assigned branch as selector; never --repo. Anything not parsed as exactly that form stays refused.
    try:
        t = shlex.split(seg)
    except ValueError:
        return False
    if len(t) < 3 or not re.search(r'(^|[\\/])gh(\.exe)?$', t[0], re.I) or t[1] != 'pr' or \
            t[2] not in ('create', 'new', 'comment'):
        return False
    rest, pos, i = t[3:], [], 0
    while i < len(rest):
        x = rest[i]
        name, eq, val = x.partition('=')
        if x.startswith('-R') or name == '--repo':
            return False
        if x.startswith('-H') or name == '--head':
            if x in ('-H', '--head'):
                i += 1
                val = rest[i] if i < len(rest) else ''
            elif not eq:
                val = x[2:]
            if val != w[1]:
                return False
        elif x in ('-b', '--body', '-F', '--body-file'):
            i += 1
        elif not x.startswith('-'):
            pos.append(x)
        i += 1
    return t[2] != 'comment' or pos in ([], [w[1]])


def gh_refused(cmd, w=None):
    # gh api: refused with a write method, or with a body flag and no explicit method (gh then posts).
    # The method flag is also found inside a cluster of the boolean short flag -i (-iX DELETE, -iXDELETE).
    hits = []
    for seg0 in re.split(r'[;|&\n()`{}]+', cmd):
        seg = seg0.lower()
        toks = [t.strip('\'"') for t in seg.split()]
        for i, tok in enumerate(toks):
            if not re.search(r'(^|[\\/])gh(\.exe)?$', tok):
                continue
            rest, words, j = toks[i + 1:], [], 0
            while j < len(rest) and len(words) < 2:
                if rest[j] in ('-r', '--repo'):
                    j += 2
                elif rest[j].startswith('-'):
                    j += 1
                else:
                    words.append(rest[j])
                    j += 1
            if '--show-token' in rest or (words == ['auth', 'status'] and
                                          any(re.match(r'-[a-z]*t', x) for x in rest)):
                hits.append('--show-token')
            if words and words[0] == 'api':
                methods, body = [], False
                for k, x in enumerate(rest):
                    m = re.match(r'-i*x=?(.*)$', x)
                    if x == '--method' and k + 1 < len(rest):
                        methods.append(rest[k + 1])
                    elif x.startswith('--method='):
                        methods.append(x[9:])
                    elif m:
                        methods.append(m.group(1) or (rest[k + 1] if k + 1 < len(rest) else ''))
                    if (x in GH_API_BODY or x.startswith(('--field=', '--raw-field=', '--input='))
                            or re.match(r'-f\S', x)):
                        body = True
                if any(m in GH_API_WRITE for m in methods) or (body and not methods):
                    hits.append('api ' + ('/'.join(methods) or 'body'))
            elif len(words) == 2 and words[1] in GH_REFUSED.get(words[0], ()) and \
                    not (w and words[0] == 'pr' and simple(cmd) is not None and w_pr_ok(seg0, w)):
                hits.append(words[0] + ' ' + words[1])
    return hits


FILE_TOOLS = ('Edit', 'Write', 'NotebookEdit', 'MultiEdit')


def norm(p):
    return os.path.normcase(os.path.realpath(p))


def file_refusal(d, ti):
    # '' when a worker file-tool target lies inside its assigned worktree; otherwise the reason (fails closed).
    try:
        path = ti.get('notebook_path') if d.get('tool_name') == 'NotebookEdit' else ti.get('file_path')
        base = os.environ.get('CLAUDE_PROJECT_DIR') or d.get('cwd')
        # Claude Code sends absolute paths, but leaves paths over 4096 characters unexpanded (~, spaces): refuse
        # anything not absolute rather than guess its expansion (RV-FG I-1).
        if not isinstance(path, str) or not os.path.isabs(path) or not isinstance(base, str) or not os.path.isdir(base):
            return 'no absolute target path or no assigned worktree'
        p = subprocess.run(['git', '-C', base, 'rev-parse', '--path-format=absolute', '--show-toplevel',
                            '--git-dir', '--git-common-dir'], capture_output=True, text=True, timeout=5)
        top, gd, common = p.stdout.split('\n')[:3]
        if p.returncode or not top or norm(gd) == norm(common):
            return 'the assigned folder is not a linked worktree'
        root, target = norm(top), norm(path)
        if os.path.commonpath([root, target]) != root:
            return 'target outside the assigned worktree %s' % top
        if os.path.relpath(target, root).split(os.sep)[0] == '.git':
            return 'the worktree .git link defines its identity'  # RV-FG M-3
        return ''
    except Exception as e:
        return 'path check failed (%s)' % type(e).__name__


def main():
    raw = sys.stdin.read()
    try:
        d = json.loads(raw)
    except Exception:
        d = {}
    if not isinstance(d, dict):
        d = {}
    ti = d.get('tool_input') or {}
    cmd = ti.get('command', '') if isinstance(ti, dict) else ''
    if not isinstance(cmd, str):
        cmd = str(cmd)
    log = os.environ.get('WORKER_GUARD_LOG')
    decision, reason = 'pass', ''
    shell = d.get('tool_name') in ('Bash', 'PowerShell', 'Monitor')
    refused, ops, byp = is_refused(cmd) if shell else (False, [], [])
    gh = gh_refused(cmd) if shell and not refused else []
    # git runs only for calls that would be refused, or for every call when logging (review GB4-24)
    ftool = d.get('tool_name') in FILE_TOOLS
    dirs = git_dirs(d.get('cwd')) if refused or gh or log or ftool else None
    is_worker = worker_call(d, dirs)
    if ftool and is_worker:
        why = file_refusal(d, ti)
        if why:
            decision = 'deny'
            reason = ('Worker file guard: %s refused for a worker: %s. Write only inside your assigned worktree.'
                      % (d.get('tool_name'), why))
    if shell:
        if not is_worker:
            refused, gh = False, []
        w = mode_w(dirs) if refused or gh else None
        if w:
            refused, ops, byp = is_refused(cmd, w)
            gh = [] if refused else gh_refused(cmd, w)
        if refused:
            decision = 'deny'
            reason = ('Worker git guard: git ref-changing, configuration or bypass operation refused '
                      'for a worker (ops=%s, bypass=%s). Commits, merges and pushes are Lead-only.'
                      % (ops, byp))
        elif gh:
            decision = 'deny'
            reason = ('Worker git guard: GitHub CLI publication, repository, workflow, secret, '
                      'alias or credential operation refused for a worker (gh=%s). Pull '
                      'requests, releases and other publication are Lead-only.' % gh)
    if log:
        rec = {'ts': datetime.datetime.now(datetime.timezone.utc).isoformat(),
               'tool_name': d.get('tool_name'), 'agent_id': d.get('agent_id'),
               'agent_type': d.get('agent_type'), 'cwd': d.get('cwd'),
               'command': cmd[:500], 'is_worker': is_worker, 'decision': decision}
        if ftool and isinstance(ti, dict):
            rec['target'] = str(ti.get('notebook_path' if d.get('tool_name') == 'NotebookEdit' else 'file_path'))[:500]
        try:
            with open(log, 'a', encoding='utf-8') as f:
                f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        except Exception:
            pass
    if decision == 'deny':
        sys.stderr.write(reason + '\n')
        sys.exit(2)
    sys.exit(0)


if __name__ == '__main__':
    main()

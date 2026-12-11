"""(160) sf-private에 자동으로 올리는 스크립트들이 같이 쓰는 「받아서 내 커밋 위로 올리기」.

예전: git pull -q --rebase --autostash
  → VM 크론 */10 `cd ~/sf-private && git pull` 과 같은 분(10:20·13:20·21:40·21:50 …)에 돌면, 그쪽 fetch가 FETCH_HEAD를
    모든 가지(main + public-history-backup)로 덮어써서 「fatal: Cannot rebase onto multiple branches」 (159·160 kal_monthly --fsc 매일).
지금: fetch origin main → rebase origin/main — FETCH_HEAD를 안 읽고 원격 추적 가지(origin/main)를 써서 겹쳐도 안 깨짐.

쓰는 법: from priv_git import pull_rebase  /  r = pull_rebase(git)   (git = 그 스크립트의 git 실행 함수, CompletedProcess 반환)
"""


def pull_rebase(gitfn):
    r = gitfn('fetch', '-q', 'origin', 'main')
    if r.returncode:
        return r
    return gitfn('rebase', '-q', '--autostash', 'origin/main')

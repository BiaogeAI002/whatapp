# wa-test 只读审计副本 · 2026-11-28 08:24（内置自记版）

> **这是只读审计副本，不参与执行。** 现行规则以群公告与运维Ops 的回执为准。
> 本文件不随 `/home/biaogeai002/.local/bin/wa-test` 自动更新，版本历史看台账各笔的 sha256 与行数。

## 与上一份快照的关系

本文件是**新增**，不覆盖前一份：`docs/quality/WA-TEST-SNAPSHOT-20261128.md`（211 行 / `5d25f3a5…`）继续代表「2026-11-28 08:16:46 那一刻」的只读历史；本文件代表「08:24:28 那一刻」。两份并存，**现行版以本文件为准**，历史用途各看各的日期。

两版之间发生了什么（§266，运维Ops 交付）：`wa-test` 增加**内置自记**——启动时对 `$0` 只算一次 `GATE_SHA`/`GATE_LINES`，此后取锁、可重入、释放四处打印都引用**同一个变量**（不是各算一次 `sha256sum`）。这样每条 gated 日志都自带闸门版本，「窗口内未变」不再靠两次取样相等或 mtime 反推。副作用一例：`scripts/tests/test_full_db_gate.py` 断言 stderr 含 `released (exit 2)` 原文，故自记字段只能**追加**、不能改写原句（Ops 首次改措辞导致 `make check-fast` 红在 `Makefile:97`，已回滚后改为追加）。

## 版本标识（抄自磁盘，2026-11-28 08:26 读取）

```
路径      /home/biaogeai002/.local/bin/wa-test
行数      225
字节      9983
权限      755
mtime     2026-11-28 08:24:28 (+08:00)
sha256    1fbbb37ca52316acada90d9688ab555d7327220d8311b84f8d1c123ab0c788c4
前两版    211 行 / 5d25f3a5e1bdfb3c9300b852496d4e26103e2fa5f8f73f174de481ee8d806aed（可重入修复）
          132 行 / e5a29fe1893fa512c15c4da6b04c0cc9e0ef7a39668643552d26016a38bdaef3（自锁缺陷版）
```

## 全文（逐字节抄录；任何执行用途都以磁盘上那份为准）

```bash
#!/bin/bash
# wa-test —— 全队测试并发闸门（最多 2 个测试进程同时在跑）
#
# 背景：本机 15G 内存 + 4G swap，单个 vitest/pytest 峰值 1.5–2.5G。
# 三个以上并发测试会触发内核 OOM kill（journalctl 可见 oom-kill），
# 表现为 pytest/vitest 莫名被 SIGTERM/143 杀掉、库被连带清掉，看起来像"被人删库"。
#
# 用法：
#   wa-test <命令及其参数>
#   例：wa-test env DATABASE_URL=... uv run pytest tests/integration/ -q --no-cov
#       wa-test ./node_modules/.bin/vitest run
#       WA_TEST_TYPE=both wa-test make check
#
# 行为（两层）：
#   1) 槽位：拿到两个槽位之一才执行，否则最多等 WA_TEST_WAIT 秒（默认 600）后失败退出 75。
#   2) 类型锁：同类**同时只允许一份**（pytest 一份、vitest 一份）。
#      拿到槽位但同类已在跑 -> 立即释放槽位，等下一轮；等到 WA_TEST_WAIT 仍拿不到则退出 75。
#      语义：同类第二份是"排队等，前一份在超时前释放就接着跑（exit 0）；超时仍没轮到则 exit 75"。
#   3) 死锁规避：类型锁是非阻塞的，且**取不到时先释放槽位再睡**，
#      因此两个同类等待者不会各占一槽互相等。
#
# 类型判定（2026-11-28 修）：
#   旧版只看 argv 里有没有 pytest / vitest 字样，判不出就**不拿类型锁**。
#   于是 `wa-test make check` 这种包法只占槽位、不带类型锁——它内部的 pytest 与另一条线的
#   pytest 并行跑，正好是本闸门要防的 OOM 场景（实测发生过一次）。
#   现行规则：
#     · 显式 WA_TEST_TYPE=pytest|vitest|both|none 优先（覆盖推定）；
#     · 否则按 argv 推定：只含 pytest → pytest，只含 vitest → vitest；
#     · **两者都不含、或两者都含 → 两把锁都拿**（判不出类型就按最危险的情况处理）。
#   两把锁的获取顺序固定 pytest → vitest，所有进程同一顺序，不会死锁。
#
# 可重入（2026-11-28 修，修前实测会自锁）：
#   `wa-test make check-fast` 死锁：外层 argv 里既无 pytest 也无 vitest → 判不出类型
#   → 外层取【pytest+vitest 两把】；而 check-fast 的前端段（Makefile :103）自己又调
#   `WA_TEST_TYPE=vitest wa-test pnpm -r test`，要的 vitest 锁正被它的父进程持有
#   → 子等父、父等子，空耗到 WAIT=600s 才 exit 75。
#   实测：2026-11-28 08:05:31 起跑（外层 wa-test pid 1002742 / make 1002743），
#   08:15 仍停在「类型锁（vitest）被占，让出 slot 2 继续等（已等 585s）」，
#   被 Chief 以 TERM 停止；日志 ops/logs/checkfast-696371d-4c72.log，
#   同一形态在 /var/tmp/qa-checkfast-080601/checkfast.log 又空耗 9:29，
#   两条 run 合计空等约 20 分钟、一行测试都没跑到前端段之后。
#   修法：取到锁后 export WA_TEST_HELD=<本次持有的类型> + WA_TEST_HELD_LOCKDIR=<锁目录>；
#   进入时若「本次类型 ⊆ WA_TEST_HELD」且锁目录相同 → 视为已在祖先的独占段内，
#   **不再取锁、也不再占槽**，直接 exec；只缺部分类型时只补取缺的那几把（不占槽）。
#   互斥不受影响：标记只经进程环境继承，两个**并列**的 run 各自没有祖先标记，
#   仍要争同一把锁（见下方 ③ 验收）。
#   注意：WA_TEST_HELD 是内部标记，不要手工设置，否则相当于自行声明已在独占段内。
#
# 可调项（只为验证/测试用；生产默认值不变）：
#   WA_TEST_WAIT     等待上限秒数，默认 600
#   WA_TEST_TYPE     强制类型：pytest|vitest|both|none
#   WA_TEST_LOCKDIR  锁目录，默认 /var/tmp/wa-test-slots（仅供隔离自测）
set -u
# 自记闸门版本（§266）：本进程启动时对自身文件算一次，之后每次打印都用同一个变量。
# 目的：经闸门的运行日志自带「取用时的版本」，不再靠 mtime 或后续事件反推。
# 盲区（写进判据）：记的是「本进程读到的那个文件」；运行中脚本被整体替换时，
#   bash 仍按已读入内容继续执行，所以只能证明「取用时的版本」，不能宣称「运行全程都是这一版」。
GATE_SHA="unknown"; GATE_LINES="unknown"
if command -v sha256sum >/dev/null 2>&1 && [ -r "$0" ]; then
  GATE_SHA=$(sha256sum "$0" 2>/dev/null | cut -d' ' -f1)
  GATE_LINES=$(wc -l <"$0" 2>/dev/null | tr -d ' ')
fi
[ -n "${GATE_SHA:-}" ] || GATE_SHA="unknown"
[ -n "${GATE_LINES:-}" ] || GATE_LINES="unknown"

WAIT=${WA_TEST_WAIT:-600}
# 锁目录：默认固定路径，不读 TMPDIR。旧版按 ${TMPDIR:-/var/tmp} 取目录，
# 谁不设 TMPDIR=/var/tmp 就会在别的目录拿到"slot 1"，两个会话各管一套、闸门失效。
LOCKDIR=${WA_TEST_LOCKDIR:-/var/tmp/wa-test-slots}
if [ "${TMPDIR:-}" != "/var/tmp" ]; then
  echo "[wa-test] 警告：TMPDIR=${TMPDIR:-<未设>}（应为 /var/tmp）；锁目录已固定为 $LOCKDIR，闸门仍生效。" >&2
fi
mkdir -p "$LOCKDIR" 2>/dev/null
echo "[wa-test] gate_sha256=$GATE_SHA gate_lines=$GATE_LINES lockdir=$LOCKDIR" >&2

# 类型判定
types=()
override=${WA_TEST_TYPE:-}
if [ -n "$override" ]; then
  case "$override" in
    pytest|vitest) types=("$override") ;;
    both)          types=(pytest vitest) ;;
    none)          types=() ;;
    *)
      echo "[wa-test] REFUSED: WA_TEST_TYPE=$override 不合法（只接受 pytest|vitest|both|none）" >&2
      exit 2
      ;;
  esac
else
  has_py=0; has_vt=0
  for arg in "$@"; do
    case "$arg" in *pytest*) has_py=1 ;; esac
    case "$arg" in *vitest*) has_vt=1 ;; esac
  done
  if   [ "$has_py" = 1 ] && [ "$has_vt" = 0 ]; then types=(pytest)
  elif [ "$has_py" = 0 ] && [ "$has_vt" = 1 ]; then types=(vitest)
  else types=(pytest vitest)   # 判不出（都不含）或两类都含 → 两把都拿
  fi
fi
type_label="无"; [ "${#types[@]}" -gt 0 ] && type_label="${types[*]}"

# 可重入判定：祖先 wa-test 已持有本次要的类型锁时，不再重复取（防自锁，见头部记录）
inside=0
if [ -n "${WA_TEST_HELD:-}" ] && [ "${WA_TEST_HELD_LOCKDIR:-}" = "$LOCKDIR" ]; then
  missing=()
  for t in "${types[@]}"; do
    case " ${WA_TEST_HELD} " in
      *" $t "*) ;;
      *) missing+=("$t") ;;
    esac
  done
  if [ "${#missing[@]}" -eq 0 ]; then
    echo "[wa-test] 可重入：$type_label 已由祖先持有（WA_TEST_HELD=\"$WA_TEST_HELD\"），不取锁也不占槽，直接执行 gate_sha256=$GATE_SHA" >&2
    "$@"
    exit $?
  fi
  inside=1
  types=("${missing[@]}")
  type_label="${types[*]}"
  echo "[wa-test] 可重入：只补取祖先未持有的类型锁（$type_label），不再占槽" >&2
fi

type_fd() {   # 给类型分配固定 fd：pytest=8、vitest=7（顺序也按这个来）
  case "$1" in
    pytest) echo 8 ;;
    vitest) echo 7 ;;
  esac
}

waited=0

# 把本次持有的类型并进 WA_TEST_HELD 再执行子命令：子段据此判定「已在祖先独占段内」
held_export() {
  local all="${WA_TEST_HELD:-}" t
  for t in "${types[@]}"; do all="${all:+$all }$t"; done
  export WA_TEST_HELD="$all"
  export WA_TEST_HELD_LOCKDIR="$LOCKDIR"
}

while :; do
  # 已确认在祖先的独占段内：只争缺失的类型锁，不占槽（占槽会和祖先卡在同一槽位互等）
  if [ "$inside" = 1 ]; then
    ok=1
    for t in "${types[@]}"; do
      fd=$(type_fd "$t")
      eval "exec $fd>\"\$LOCKDIR/type-$t\""
      if ! flock -n "$fd"; then
        ok=0
        eval "exec $fd>&-"
        break
      fi
    done
    if [ "$ok" = 1 ]; then
      echo "[wa-test] 补取类型锁成功：$type_label（继承祖先独占段，未占槽）gate_sha256=$GATE_SHA" >&2
      held_export
      "$@"
      rc=$?
      for t in "${types[@]}"; do eval "exec $(type_fd "$t")>&-"; done
      exit $rc
    fi
    for t in "${types[@]}"; do eval "exec $(type_fd "$t")>&-" 2>/dev/null; done
    echo "[wa-test] 缺失的类型锁（$type_label）被占，继续等（已等 ${waited}s）" >&2
    if [ "$waited" -ge "$WAIT" ]; then
      echo "[wa-test] 补取 $type_label 等了 ${waited}s 仍拿不到，放弃（exit 75）。先看谁在跑：pgrep -fa 'pytest|vitest'" >&2
      exit 75
    fi
    sleep 5
    waited=$((waited+5))
    continue
  fi

  slot=""
  for s in 1 2; do
    exec 9>"$LOCKDIR/slot$s"
    if flock -n 9; then slot=$s; break; fi
    exec 9>&-
  done

  if [ -n "$slot" ]; then
    ok=1
    for t in "${types[@]}"; do
      fd=$(type_fd "$t")
      eval "exec $fd>\"\$LOCKDIR/type-$t\""
      if ! flock -n "$fd"; then
        ok=0
        eval "exec $fd>&-"
        break
      fi
    done

    if [ "$ok" = 1 ]; then
      echo "[wa-test] slot $slot acquired after ${waited}s: $*" >&2
      echo "[wa-test] 类型锁已取得：$type_label" >&2
      echo "[wa-test] acquire slot=$slot gate_sha256=$GATE_SHA gate_lines=$GATE_LINES" >&2
      held_export
      "$@"
      rc=$?
      for t in "${types[@]}"; do eval "exec $(type_fd "$t")>&-"; done
      flock -u 9
      echo "[wa-test] slot $slot released (exit $rc) gate_sha256=$GATE_SHA gate_lines=$GATE_LINES" >&2
      exit $rc
    fi

    # 某把类型锁被占：先释放槽位再等，避免两个等待者各占一槽互相等死
    for t in "${types[@]}"; do eval "exec $(type_fd "$t")>&-" 2>/dev/null; done
    flock -u 9
    exec 9>&-
    echo "[wa-test] 类型锁（$type_label）被占，让出 slot $slot 继续等（已等 ${waited}s）" >&2
    if [ "$waited" -ge "$WAIT" ]; then
      echo "[wa-test] 等了 ${waited}s 仍拿不到 $type_label 执行权，放弃（exit 75）。先看谁在跑：pgrep -fa 'pytest|vitest'" >&2
      exit 75
    fi
    sleep 5
    waited=$((waited+5))
    continue
  fi

  # 两个槽位都被占用
  if [ "$waited" -ge "$WAIT" ]; then
    echo "[wa-test] 两个槽位都被占用，等了 ${waited}s 仍无空闲，放弃（exit 75）。先看谁在跑：pgrep -fa 'pytest|vitest'" >&2
    exit 75
  fi
  sleep 5
  waited=$((waited+5))
done
```

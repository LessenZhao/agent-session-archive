#!/bin/bash
cd "$(dirname "$0")"

# Step 1: Choose source
SOURCE=$(osascript -e '
choose from list {"Codex", "Claude", "两者都"} with prompt "归档哪些来源？" default items {"两者都"}
' 2>/dev/null)

if [ -z "$SOURCE" ]; then
    echo "已取消。"
    sleep 3
    exit 0
fi

# Convert selection to flags
ARCHIVE_CODEX=false
ARCHIVE_CLAUDE=false
IFS=',' read -ra ITEMS <<< "$SOURCE"
for item in "${ITEMS[@]}"; do
    case "$item" in
        Codex) ARCHIVE_CODEX=true ;;
        Claude) ARCHIVE_CLAUDE=true ;;
        两者都) ARCHIVE_CODEX=true; ARCHIVE_CLAUDE=true ;;
    esac
done

# Step 2: Choose month
SINCE=$(osascript -e '
set monthInput to display dialog "归档哪个月？\n留空 = 全部历史\n格式: 2026-06" default answer "" with title "选择月份" buttons {"取消", "确定"} default button "确定"
if button returned of monthInput is "取消" then return ""
set v to text returned of monthInput
return v
' 2>/dev/null)

if [ -z "$SINCE" ]; then
    SINCE_FLAG=""
else
    # Validate format YYYY-MM
    if ! echo "$SINCE" | grep -qE '^[0-9]{4}-[0-9]{2}$'; then
        echo "月份格式错误: $SINCE (应为 YYYY-MM)，将归档全部历史"
        SINCE_FLAG=""
    else
        SINCE_FLAG="--since $SINCE"
    fi
fi

# Step 3: Choose output directory
OUTPUT=$(osascript -e 'POSIX path of (choose folder with prompt "选择归档输出目录")' 2>/dev/null)

if [ -z "$OUTPUT" ]; then
    echo "已取消。"
    sleep 3
    exit 0
fi
# Remove trailing slash
OUTPUT="${OUTPUT%/}"

clear

if $ARCHIVE_CODEX; then
    echo "=== 正在归档 Codex 会话 ==="
    echo "  输出目录: $OUTPUT/codex"
    if [ -n "$SINCE_FLAG" ]; then echo "  月份筛选: $SINCE"; else echo "  月份: 全部历史"; fi
    echo ""
    python3 tools/archive_codex_clean_transcripts.py --all-history $SINCE_FLAG --output-root "$OUTPUT/codex"
    echo ""
fi

if $ARCHIVE_CLAUDE; then
    echo "=== 正在归档 Claude Code 会话 ==="
    echo "  输出目录: $OUTPUT/claude"
    if [ -n "$SINCE_FLAG" ]; then echo "  月份筛选: $SINCE"; else echo "  月份: 全部历史"; fi
    echo ""
    python3 tools/archive_claude_clean_transcripts.py --all-history $SINCE_FLAG --output-root "$OUTPUT/claude"
    echo ""
fi

echo "=== 归档完成，5秒后自动关闭 ==="
sleep 5
exit

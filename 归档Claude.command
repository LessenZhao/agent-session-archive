#!/bin/bash
cd "$(dirname "$0")"
clear
echo "=== 正在归档 Claude Code 会话 ==="
echo ""
python3 tools/archive_claude_clean_transcripts.py --all-history
echo ""
echo "=== 归档完成，5秒后自动关闭 ==="
sleep 5
exit

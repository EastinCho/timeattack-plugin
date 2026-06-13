#!/bin/bash
# 타임어택 Python CLI 원클릭 실행
# 더블클릭 → CSV 선택창 → 진행일자 선택 → 자동 스크래핑/요약 → timeattack.json 생성

set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
CLI_DIR="$PROJECT_DIR/python_cli"

cd "$CLI_DIR"

clear
echo "╔═══════════════════════════════════════╗"
echo "║  ⚡ 타임어택 JSON 생성기                ║"
echo "╚═══════════════════════════════════════╝"
echo ""

# macOS 파일 선택 다이얼로그
CSV_PATH=$(osascript <<'EOF'
try
  set csvFile to choose file with prompt "타임어택 CSV 파일을 선택하세요" of type {"csv", "public.comma-separated-values-text"}
  POSIX path of csvFile
on error
  return ""
end try
EOF
)

if [ -z "$CSV_PATH" ]; then
  echo "❌ 취소됨"
  sleep 1
  exit 0
fi

echo "📄 선택된 CSV: $CSV_PATH"
echo ""

# venv 없으면 안내
if [ ! -d ".venv" ]; then
  echo "⚠️  최초 설정이 필요합니다. 아래 명령을 터미널에서 실행해주세요:"
  echo ""
  echo "  cd $CLI_DIR"
  echo "  python3 -m venv .venv"
  echo "  source .venv/bin/activate"
  echo "  pip install -r requirements.txt"
  echo ""
  echo "그리고 .env 파일에 클로드(ANTHROPIC_API_KEY) 또는 오픈AI(OPENAI_API_KEY) 중"
  echo "하나의 키만 넣어주세요. (둘 다 넣으면 에러)"
  sleep 5
  exit 1
fi

# venv 활성화 + 대화형 실행 (날짜 선택)
source .venv/bin/activate
python main.py --csv "$CSV_PATH" --yes -o "$CLI_DIR/timeattack.json"

echo ""
echo "✅ 완료! $CLI_DIR/timeattack.json"
echo "📁 폴더를 Finder에서 엽니다..."
open "$CLI_DIR"

echo ""
echo "(3초 뒤 자동 종료)"
sleep 3

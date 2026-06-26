#!/bin/bash
# 一键 push 到 GitHub
# 用法: 
#   1. 在浏览器 https://github.com/new 创建一个空 repo (Public, 不要 README/.gitignore/license)
#   2. 跑: bash push_to_github.sh https://github.com/<user>/<repo>.git

set -e

if [ -z "$1" ]; then
    echo "用法: bash push_to_github.sh <git_url>"
    echo "  例如: bash push_to_github.sh https://github.com/jiayangrui05160031-cmyk/video-analysis-agent.git"
    exit 1
fi

REPO_URL="$1"

echo "=== Pre-push 安全检查 ==="
if git ls-files | grep -E "\.env$|\.env\."; then
    echo "❌ 检测到 .env 类文件被 track, 中止!"
    exit 1
fi
echo "✅ .env 安全 (gitignore)"

if git diff --cached --diff-filter=D --name-only | grep -q .; then
    echo "⚠️ 检测到删除文件, 确认是否预期"
    git diff --cached --diff-filter=D --name-only
    read -p "继续? (y/n) " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        exit 1
    fi
fi

echo "=== 添加 remote + push ==="
git remote remove origin 2>/dev/null || true
git remote add origin "$REPO_URL"

git branch -M main 2>/dev/null || git branch -M master

git push -u origin main 2>&1 || git push -u origin master 2>&1

echo ""
echo "=== 完成! ==="
echo "仓库: $REPO_URL"
echo ""
echo "下一步: 去 https://github.com/settings/tokens 生成一个有 repo scope 的 PAT,"
echo "       然后 gh auth login --with-token 升级权限, 后续可 gh repo create 直接创建."

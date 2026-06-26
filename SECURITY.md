# Security Policy

## 🔒 API Key 管理

### 永远不要 commit key!

- `.env` 文件已在 `.gitignore` (本地生效, 不入 git)
- 永远不要把 `.env` 内容复制粘贴到 issue / PR / commit message
- 永远不要在代码里硬编码 key

### 如果 key 泄漏了

1. **立即去对应平台 rotate** (作废旧 key, 生成新的)
   - OpenAI: https://platform.openai.com/api-keys
   - MiniMax: https://api.minimaxi.com/
   - DeepSeek: https://platform.deepseek.com/api_keys

2. **检查 git 历史**:
   ```bash
   # 检查 git history 里有没有泄漏的 key 前缀
   git log --all -p -S "sk-" --pickaxe-all | grep -i "api[_-]key"
   ```
   如果有, 用 `git filter-repo` 或 BFG 重写历史, **然后 force push**

3. **检查临时文件 / 历史**:
   ```bash
   # 找全盘所有可能含 key 的地方
   grep -r "sk-" /tmp/ ~/ 2>/dev/null
   ```

4. **本地 .env 重置**:
   ```bash
   rm .env
   cp .env.example .env
   # 编辑 .env 填入新 key
   ```

## 🤝 贡献规范

- PR 不要包含 `.env` 或任何 key
- 提交前跑 `git status` 确认 `.env` 没被加
- 提交前跑 pre-push 检查脚本 `bash push_to_github.sh` 会自动检查

## 🐛 报告安全漏洞

发现安全问题请直接邮件: jiayangrui05160031@users.noreply.github.com (GitHub noreply)

## 📜 许可

本项目 MIT License. 软件"按原样"提供, 不承担任何安全责任.

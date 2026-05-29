# 小红书自动发布工具

Selenium 自动化发布图文笔记到小红书创作者平台，支持 AI 生成标题和正文。

## 使用前提

- Chrome 浏览器
- Python 3.8+
- 小红书创作者账号（`creator.xiaohongshu.com`）

## 安装

```bash
pip install selenium openai Pillow requests
```

## 配置

通过环境变量配置（无需修改代码）：

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `XHS_MATERIAL_DIR` | 素材目录路径 | 脚本所在目录的 `../小红书素材` |
| `XHS_CONFIG_FILE` | DeepSeek 配置文件路径（可选） | 无 |
| `DEEPSEEK_API_KEY` | DeepSeek API Key（可选，优先于配置文件） | 无 |
| `DEEPSEEK_MODEL` | 模型名 | `deepseek-v4-flash` |
| `DEEPSEEK_API_URL` | API 地址 | `https://api.deepseek.com/v1` |

### 目录结构

```
小红书素材/          ← 存放图片素材
├─ 待发布/           ← 把要发的图放这里
├─ 已发布/           ← 发布后自动移过来（保留）
└─ 发布日志.json      ← 发布记录

小红书工具/          ← 脚本
├─ xiaohongshu.py
├─ cookies/          ← 登录 cookie（自动生成）
└─ .gitignore
```

## 用法

```bash
# 1. 首次登录（扫码）
python xiaohongshu.py login

# 2. 把图片放到 待发布/ 文件夹

# 3. 发布
python xiaohongshu.py publish
# → AI 自动生成标题描述 → 确认 → 发布

# 4. 查看状态
python xiaohongshu.py status

# 5. 查看待发布数量
python xiaohongshu.py count
```

## 发布流程

1. 脚本读取 `待发布/` 文件夹中的图片
2. 调用 DeepSeek API 根据文件名生成标题和正文
3. 显示预览，等待用户确认
4. 自动打开 Chrome → 上传图片 → 填写内容 → 发布
5. 已发布图片自动移到 `已发布/` 文件夹（保留不删除）

## 注意

- 单篇最多 9 张图片
- 发布后图片会保留在 `已发布/` 文件夹，不会删除
- Cookies 保存在本地，无需重复扫码

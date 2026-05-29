# -*- coding: utf-8 -*-
"""
小红书自动发布工具 — 图文发布
用法:
  python xiaohongshu.py login     # 首次登录（扫码）
  python xiaohongshu.py publish   # 发布待发布文件夹里的图片
  python xiaohongshu.py status    # 查看发布统计
"""

import os, sys, json, time, hashlib, shutil, argparse
from pathlib import Path
from datetime import datetime

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options

from openai import OpenAI

# ═══════════════════════════ 配置 ═══════════════════════════

BASE_DIR = Path(__file__).parent

# 素材目录：可通过环境变量 XHS_MATERIAL_DIR 指定，默认脚本所在目录的 "../小红书素材"
MATERIAL_DIR = Path(os.environ.get("XHS_MATERIAL_DIR", BASE_DIR.parent / "小红书素材"))
PENDING_DIR = MATERIAL_DIR / "待发布"
DONE_DIR = MATERIAL_DIR / "已发布"
COOKIE_DIR = BASE_DIR / "cookies"
LOG_FILE = MATERIAL_DIR / "发布日志.json"
COOKIE_FILE = COOKIE_DIR / "xh_cookies.json"

# 小红书创作者平台
CREATOR_URL = "https://creator.xiaohongshu.com"
PUBLISH_URL = "https://creator.xiaohongshu.com/publish/publish"

# DeepSeek 配置（优先用环境变量 DEEPSEEK_API_KEY，其次读指定配置文件）
CONFIG_FILE = Path(os.environ.get("XHS_CONFIG_FILE", "")) if os.environ.get("XHS_CONFIG_FILE") else None
DEEPSEEK_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-v4-flash")
DEEPSEEK_URL = os.environ.get("DEEPSEEK_API_URL", "https://api.deepseek.com/v1")

# ═══════════════════════════ 工具函数 ═══════════════════════════

def load_config():
    if CONFIG_FILE and CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text("utf-8"))
        except: pass
    return {}

def get_deepseek_client():
    cfg = load_config()
    key = cfg.get("api_key", "") or os.environ.get("DEEPSEEK_API_KEY", "")
    if not key:
        print("  ⚠️  未配置 DeepSeek API Key")
        return None
    return OpenAI(api_key=key, base_url=cfg.get("api_url", DEEPSEEK_URL))

def load_json(path):
    if path.exists():
        try: return json.loads(path.read_text("utf-8"))
        except: pass
    return {} if path.suffix == ".json" else []

def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")

def file_hash(path):
    """计算文件 MD5，用于去重"""
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()

def get_pending_images():
    """获取待发布文件夹里的所有图片"""
    exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
    files = []
    for f in sorted(PENDING_DIR.iterdir()):
        if f.suffix.lower() in exts and f.is_file():
            files.append(f)
    return files

def generate_title_description(image_paths, client):
    """调用 DeepSeek 生成标题和描述"""
    filenames = [p.name for p in image_paths]
    img_count = len(image_paths)
    
    prompt = f"""你是一个小红书内容运营专家。以下是一组产品的截图（共{img_count}张图），
文件名：{', '.join(filenames)}

请根据这些文件名推测产品内容，生成一个小红书笔记的标题和正文。

要求：
- 标题：简洁吸引人，10-20字，带 emoji
- 正文：150-300字，口语化，像真人分享
- 带上相关话题标签（#xxx），3-5个
- 语气自然，不要像营销号
- 如果文件名暗示是Python脚本工具，就围绕"效率工具"、"办公自动化"来写

输出格式：
标题：[标题内容]
正文：
[正文内容]
"""
    
    try:
        resp = client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.8,
            max_tokens=1024,
        )
        text = resp.choices[0].message.content
        
        # 解析标题和正文
        title = ""
        body = ""
        lines = text.split("\n")
        in_body = False
        for line in lines:
            if line.startswith("标题："):
                title = line.replace("标题：", "").strip()
            elif line.startswith("正文："):
                in_body = True
                body = line.replace("正文：", "").strip()
            elif in_body:
                body += "\n" + line
        
        if not title:
            title = "✨ 分享一个实用工具"
        if not body:
            body = text
            
        return title.strip(), body.strip()
    
    except Exception as e:
        print(f"  ⚠️  AI 生成失败: {e}")
        return "✨ 效率工具分享", "最近发现一个好用的工具，分享一下～\n\n#效率工具 #自动化"

# ═══════════════════════════ 浏览器控制 ═══════════════════════════

def get_driver():
    """创建 Chrome 浏览器实例"""
    options = Options()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    
    driver = webdriver.Chrome(options=options)
    driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    return driver

def login(driver):
    """登录小红书创作者平台（扫码）"""
    print("  🔑 打开创作者平台登录页...")
    driver.get("https://creator.xiaohongshu.com/login")
    time.sleep(3)
    
    print("  📱 请用小红书 App 扫码登录...")
    print("     (等待中，扫码后自动继续)")
    
    # 等待跳转到创作者中心（登录成功标志）
    WebDriverWait(driver, 120).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "div[class*='publish'], a[href*='publish'], div[class*='creator']"))
    )
    print("  ✅ 登录成功！")
    time.sleep(2)
    
    # 保存 cookies
    cookies = driver.get_cookies()
    COOKIE_DIR.mkdir(parents=True, exist_ok=True)
    save_json(COOKIE_FILE, cookies)
    print(f"  💾 Cookies 已保存")

def load_cookies(driver):
    """加载已保存的 cookies"""
    if not COOKIE_FILE.exists():
        return False
    cookies = load_json(COOKIE_FILE)
    if not cookies:
        return False
    
    driver.get(CREATOR_URL)
    time.sleep(2)
    for cookie in cookies:
        try:
            driver.add_cookie(cookie)
        except:
            pass
    driver.get(CREATOR_URL)
    time.sleep(3)
    return True

def check_login(driver):
    """检查是否已登录"""
    try:
        # 检查 URL 是否跳转到创作者中心
        WebDriverWait(driver, 5).until(
            lambda d: "login" not in d.current_url
        )
        return True
    except:
        return False

def publish_images(driver, image_paths, title, body):
    """发布图文笔记"""
    print(f"  📤 开始发布图文，共 {len(image_paths)} 张图...")
    
    # 1. 进入发布页
    driver.get(PUBLISH_URL)
    time.sleep(3)
    
    # 2. 上传图片 — 找 file input
    try:
        file_input = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "input[type='file']"))
        )
        # 上传所有图片
        file_paths = [str(p.resolve()) for p in image_paths]
        file_input.send_keys("\n".join(file_paths))
        print(f"  📎 已选择 {len(file_paths)} 张图片")
        time.sleep(3)
    except Exception as e:
        print(f"  ❌ 上传失败（找不到文件输入）: {e}")
        return False
    
    # 3. 等待图片上传完成
    print("  ⏳ 等待图片上传...")
    time.sleep(5)
    
    # 4. 填写标题
    try:
        title_input = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "input[placeholder*='标题'], input[class*='title'], div[class*='title'] input"))
        )
        title_input.clear()
        title_input.send_keys(title)
        print(f"  📝 标题: {title}")
    except:
        try:
            # 有些版本用 div[contenteditable]
            title_div = driver.find_element(By.CSS_SELECTOR, "div[contenteditable='true'][class*='title'], div[class*='note-title']")
            title_div.clear()
            title_div.send_keys(title)
            print(f"  📝 标题: {title}")
        except Exception as e:
            print(f"  ⚠️  标题填写失败: {e}")
    
    # 5. 填写正文
    try:
        body_input = WebDriverWait(driver, 5).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "div[contenteditable='true'][placeholder*='正文'], div[class*='note-text'] div[contenteditable], div[class*='desc'] div[contenteditable]"))
        )
        body_input.clear()
        body_input.send_keys(body)
        print(f"  📝 正文已填写 ({len(body)}字)")
    except Exception as e:
        print(f"  ⚠️  正文填写失败: {e}")
    
    # 6. 点击发布
    try:
        publish_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, "button[class*='publish'], button:has(span:contains('发布')), button:contains('发布'), div[class*='publish-btn']"))
        )
        publish_btn.click()
        print("  🚀 点击发布按钮")
        time.sleep(3)
        
        # 确认发布（如果有二次确认弹窗）
        try:
            confirm_btn = driver.find_element(By.CSS_SELECTOR, "div[class*='confirm'] button, button:contains('确认发布'), div[class*='dialog'] button:last-child")
            confirm_btn.click()
            print("  ✅ 确认发布")
        except:
            pass
        
        print("  ✅ 发布成功！")
        return True
    
    except Exception as e:
        print(f"  ❌ 发布失败: {e}")
        return False

# ═══════════════════════════ 主要流程 ═══════════════════════════

def cmd_login():
    """扫码登录"""
    driver = get_driver()
    try:
        login(driver)
    finally:
        driver.quit()
    print("  ✅ 登录完成")

def cmd_publish():
    """发布待发布文件夹里的图片"""
    # 获取待发布图片
    images = get_pending_images()
    if not images:
        print("  📭 待发布文件夹里没有图片")
        return
    
    # 检查是否已发布过（去重）
    log = load_json(LOG_FILE)
    published = log.get("published", [])
    published_hashes = {p["hash"] for p in published}
    
    new_images = []
    for img in images:
        h = file_hash(img)
        if h not in published_hashes:
            new_images.append((img, h))
    
    if not new_images:
        print("  📭 所有图片都已发布过，没有新内容")
        return
    
    print(f"  📸 发现 {len(new_images)} 张待发布图片")
    for img, _ in new_images:
        print(f"     - {img.name}")
    
    # 检查图片数量限制（小红书单篇最多9张）
    if len(new_images) > 9:
        new_images = new_images[:9]
        print(f"  ⚠️  小红书单篇最多9张图，只取前9张")
    
    # AI 生成标题和正文
    client = get_deepseek_client()
    if client:
        print("  🤖 AI 生成标题和描述中...")
        title, body = generate_title_description([p[0] for p in new_images], client)
    else:
        print("  ⚠️  未配置 AI，使用默认标题")
        title = "✨ 效率工具分享"
        body = "最近发现一个好用的工具，分享一下～\n\n#效率工具 #自动化"
    
    print(f"\n  📝 标题: {title}")
    print(f"  📝 正文:\n{body}\n")
    
    # 确认发布
    print("  ⏎ 按 Enter 确认发布，或 Ctrl+C 取消...")
    input()
    
    # 启动浏览器并发布
    driver = get_driver()
    try:
        # 加载 cookies
        cookies_loaded = load_cookies(driver)
        if not cookies_loaded:
            print("  ❌ 未找到登录信息，请先运行 python xiaohongshu.py login")
            return
        
        if not check_login(driver):
            print("  ❌ 登录已过期，请重新运行 python xiaohongshu.py login")
            return
        
        print("  ✅ 登录状态正常")
        
        # 发布
        img_paths = [p[0] for p in new_images]
        success = publish_images(driver, img_paths, title, body)
        
        if success:
            # 记录发布日志
            if "published" not in log:
                log["published"] = []
            for img, h in new_images:
                log["published"].append({
                    "file": img.name,
                    "hash": h,
                    "title": title[:50],
                    "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                })
                # 移到已发布文件夹
                dest = DONE_DIR / img.name
                shutil.move(str(img), str(dest))
            log["total"] = len(log["published"])
            save_json(LOG_FILE, log)
            print(f"  ✅ 已移至已发布文件夹")
    
    finally:
        driver.quit()
    
    print(f"\n  📊 共发布 {len(new_images)} 张图片")

def cmd_status():
    """查看发布状态"""
    log = load_json(LOG_FILE)
    published = log.get("published", [])
    pending = get_pending_images()
    
    print(f"\n  📊 发布统计")
    print(f"  ───────────────────")
    print(f"  总发布次数: {len(published)}")
    if published:
        print(f"  最近发布: {published[-1].get('time', '未知')}")
        print(f"  最后标题: {published[-1].get('title', '未知')}")
    print(f"  待发布图片: {len(pending)} 张")
    for p in pending:
        print(f"     - {p.name}")
    print()

def cmd_count_images():
    """查看待发布的图片数量"""
    pending = get_pending_images()
    print(len(pending))

# ═══════════════════════════ 入口 ═══════════════════════════

def main():
    parser = argparse.ArgumentParser(description="小红书自动发布工具")
    parser.add_argument("command", nargs="?", default="status",
                       choices=["login", "publish", "status", "count"],
                       help="login=扫码登录 | publish=发布 | status=查看状态 | count=待发布数量")
    
    args = parser.parse_args()
    
    if args.command == "login":
        cmd_login()
    elif args.command == "publish":
        cmd_publish()
    elif args.command == "status":
        cmd_status()
    elif args.command == "count":
        cmd_count_images()

if __name__ == "__main__":
    main()

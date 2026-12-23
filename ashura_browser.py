#!/usr/bin/env python3
"""
================================================================================
ASHURA BROWSER AUTOMATION - Single File Script
================================================================================

एक सिंगल फाइल Python स्क्रिप्ट जो Playwright (रियल Chromium ब्राउज़र) का
उपयोग करके ashuraai.site चैट API से बात करती है।

यह स्क्रिप्ट KPSDK ब्राउज़र वेरिफिकेशन चैलेंज को बायपास करती है जो纯 HTTP
क्लाइंट्स को ब्लॉक करता है। रियल ब्राउज़र का उपयोग करके, यह स्वचालित रूप से
चैलेंज को हल करता है और x-is-human हेडर भेजता है।

================================================================================
INSTALLATION
================================================================================

# डिपेंडेंसीज़ इंस्टॉल करें
pip install flask playwright

# Chromium ब्राउज़र डाउनलोड करें (Playwright के लिए ज़रूरी)
playwright install chromium

================================================================================
USAGE
================================================================================

# स्क्रिप्ट चलाएं
python ashura_browser.py

# ब्राउज़र में खोलें
http://localhost:5000

या सीधे API का उपयोग करें:
curl -X POST http://localhost:5000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Hello!", "model": "ashura-v1"}'

================================================================================
RENDER DEPLOYMENT
================================================================================

Render पर डिप्लॉय करने के लिए:

1. इस फाइल को ashura_browser.py नाम से सेव करें
2. एक render.yaml फाइल बनाएं:

   services:
     - type: web
       env: python
       buildCommand: pip install flask playwright && playwright install chromium --with-deps
       startCommand: python ashura_browser.py
       envVars:
         - key: PORT
           value: 10000

3. GitHub पर पुश करें और Render से कनेक्ट करें

⚠️ नोट: Render फ्री टियर पर Chromium इंस्टॉलेशन मेमोरी लिमिट की वजह से
   विफल हो सकता है। पेड टियर या Docker का उपयोग करें।

================================================================================
HOW IT WORKS
================================================================================

1. Playwright रियल Chromium ब्राउज़र लॉन्च करता है
2. ब्राउज़र ashuraai.site/chat पर नेविगेट करता है
3. साइट का KPSDK चैलेंज ऑटोमैटिकली हल हो जाता है (ब्राउज़र फिंगरप्रिंट के साथ)
4. पेज के अंदर से fetch API का उपयोग करके चैट मैसेज भेजा जाता है
5. ब्राउज़र ऑटोमैटिकली x-is-human हेडर शामिल करता है
6. SSE स्ट्रीम से रिस्पॉन्स पढ़ा जाता है और वापस भेजा जाता है

================================================================================
"""

import asyncio
import glob
import json
import os
import sys
import threading
import time
from flask import Flask, request, jsonify, render_template_string
from playwright.async_api import async_playwright

app = Flask(__name__)

# ग्लोबल ब्राउज़र इंस्टेंस (रिक्वेस्ट के बीच रीयूज़ किया जाता है)
_browser = None
_playwright = None
_browser_lock = threading.Lock()
_browser_ready = threading.Event()
_browser_init_error = None

# Chromium executable path (Render/Docker के लिए)
CHROMIUM_PATH = os.environ.get(
    "PLAYWRIGHT_BROWSERS_PATH",
    os.path.expanduser("~/.cache/ms-playwright"),
)

# लाइव टेस्टिंग HTML पेज
HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>ASHURA Chat - Live Testing</title>
    <style>
        * { box-sizing: border-box; margin: 0; padding: 0; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            padding: 20px;
        }
        .container {
            max-width: 800px;
            margin: 0 auto;
            background: white;
            border-radius: 12px;
            box-shadow: 0 10px 40px rgba(0,0,0,0.2);
            overflow: hidden;
        }
        header {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 24px;
            text-align: center;
        }
        header h1 { font-size: 28px; margin-bottom: 8px; }
        header p { opacity: 0.9; font-size: 14px; }
        .content { padding: 24px; }
        .status {
            display: flex;
            align-items: center;
            gap: 10px;
            margin-bottom: 20px;
            padding: 12px;
            border-radius: 8px;
            font-size: 14px;
        }
        .status.ok { background: #d4edda; color: #155724; border: 1px solid #c3e6cb; }
        .status.error { background: #f8d7da; color: #721c24; border: 1px solid #f5c6cb; }
        .status.loading { background: #fff3cd; color: #856404; border: 1px solid #ffeeba; }
        .dot { width: 8px; height: 8px; border-radius: 50%; background: currentColor; animation: pulse 2s infinite; }
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.5; } }
        
        .form-group { margin-bottom: 16px; }
        label { display: block; margin-bottom: 6px; font-weight: 600; color: #333; font-size: 14px; }
        select, textarea {
            width: 100%;
            padding: 12px;
            border: 2px solid #e1e5e9;
            border-radius: 8px;
            font-size: 14px;
            font-family: inherit;
        }
        select { height: 44px; background: #f8f9fa; }
        textarea { height: 100px; resize: vertical; font-family: inherit; }
        
        button {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            border: none;
            padding: 14px 28px;
            border-radius: 8px;
            font-size: 16px;
            font-weight: 600;
            cursor: pointer;
            transition: transform 0.2s, box-shadow 0.2s;
        }
        button:hover { transform: translateY(-2px); box-shadow: 0 4px 12px rgba(102,126,234,0.4); }
        button:disabled { opacity: 0.6; cursor: not-allowed; transform: none; }
        
        #response-area {
            margin-top: 24px;
            border-top: 2px solid #e1e5e9;
            padding-top: 20px;
        }
        .response-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 12px;
            font-size: 13px;
            color: #666;
        }
        .response-content {
            background: #f8f9fa;
            border: 1px solid #e1e5e9;
            border-radius: 8px;
            padding: 16px;
            white-space: pre-wrap;
            font-family: 'Segoe UI', sans-serif;
            line-height: 1.6;
            min-height: 100px;
        }
        .error-msg { color: #d32f2f; background: #ffebee; }
        .success-msg { color: #2e7d32; background: #e8f5e9; }
        
        .model-badge {
            display: inline-block;
            background: #e3f2fd;
            color: #1976d2;
            padding: 4px 10px;
            border-radius: 20px;
            font-size: 12px;
            font-weight: 600;
            margin-bottom: 12px;
        }
        
        .docs {
            margin-top: 30px;
            padding: 20px;
            background: #f8f9fa;
            border-radius: 8px;
            font-size: 13px;
            color: #666;
        }
        .docs h3 { color: #333; margin-bottom: 10px; }
        .docs code { background: #e9ecef; padding: 2px 6px; border-radius: 4px; font-family: monospace; }
    </style>
</head>
<body>
    <div class="container">
        <header>
            <h1>🤖 ASHURA Chat</h1>
            <p>Live Testing with Playwright Browser Automation</p>
        </header>
        
        <div class="content">
            <div class="status" id="status">
                <div class="dot"></div>
                <span>कनेक्ट हो रहा है...</span>
            </div>
            
            <div class="form-group">
                <label>मॉडल चुनें</label>
                <select id="modelSelect">
                    <option value="ashura-v1">ASHURA V1</option>
                    <option value="ashura-v1-mini">ASHURA V1 Mini</option>
                    <option value="glm-5-3-flash">GLM 5.3 Flash</option>
                    <option value="glm-5-2">GLM 5.2</option>
                    <option value="nemotron-3-ultra">Nemotron 3 Ultra</option>
                    <option value="qwen-3-6-27b">Qwen 3.6 27B</option>
                </select>
            </div>
            
            <div class="form-group">
                <label>मैसेज टाइप करें</label>
                <textarea id="messageInput" placeholder="हैलो, कैसे हो?"></textarea>
            </div>
            
            <button id="sendBtn" onclick="sendMessage()">भेजें</button>
            
            <div id="response-area" style="display:none;">
                <div class="response-header">
                    <span><strong>रिस्पॉन्स:</strong></span>
                    <span id="responseTime"></span>
                </div>
                <div id="responseContent" class="response-content"></div>
            </div>
        </div>
        
        <div class="docs">
            <h3>📖 कैसे उपयोग करें</h3>
            <p>1. मॉडल चुनें और मैसेज टाइप करें</p>
            <p>2. "भेजें" बटन पर क्लिक करें</p>
            <p>3. स्क्रिप्ट Playwright से रियल Chromium ब्राउज़र खोलेगी</p>
            <p>4. ब्राउज़र ashuraai.site पर चैलेंज हल करेगा और मैसेज भेजेगा</p>
            <p>5. रिस्पॉन्स नीचे दिखाया जाएगा</p>
            
            <h3>🔧 API एंडपॉइंट</h3>
            <p><code>POST /api/chat</code></p>
            <p>बॉडी: <code>{"message": "नमस्ते", "model": "ashura-v1"}</code></p>
            
            <h3>⚠️ ज़रूरी शर्तें</h3>
            <p>• Playwright के लिए Chromium इंस्टॉल होना चाहिए</p>
            <p>• कम से कम 512MB रैम (ब्राउज़र के लिए)</p>
            <p>• इंटरनेट कनेक्शन (ashuraai.site तक पहुंच)</p>
        </div>
    </div>

    <script>
        async function checkStatus() {
            try {
                const res = await fetch('/api/health');
                const data = await res.json();
                const status = document.getElementById('status');
                status.innerHTML = '<div class="dot"></div><span>ब्राउज़र तैयार: ' + data.backend + '</span>';
                status.className = 'status ok';
            } catch (e) {
                const status = document.getElementById('status');
                status.innerHTML = '<div class="dot"></span><span>एरर: ब्राउज़र शुरू नहीं हुआ</span>';
                status.className = 'status error';
            }
        }
        
        async function sendMessage() {
            const message = document.getElementById('messageInput').value.trim();
            const model = document.getElementById('modelSelect').value;
            const btn = document.getElementById('sendBtn');
            const responseArea = document.getElementById('response-area');
            const responseContent = document.getElementById('responseContent');
            const responseTime = document.getElementById('responseTime');
            
            if (!message) {
                alert('कृपया मैसेज टाइप करें');
                return;
            }
            
            btn.disabled = true;
            btn.textContent = 'प्रोसेस हो रहा है...';
            responseArea.style.display = 'block';
            responseContent.textContent = 'ब्राउज़र शुरू हो रहा है, कृपया प्रतीक्षा करें...';
            responseContent.className = 'response-content';
            responseTime.textContent = '';
            
            const startTime = Date.now();
            
            try {
                const res = await fetch('/api/chat', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ message: message, model: model })
                });
                
                const data = await res.json();
                const elapsed = ((Date.now() - startTime) / 1000).toFixed(2);
                responseTime.textContent = 'समय: ' + elapsed + ' सेकंड';
                
                if (data.error) {
                    responseContent.textContent = 'एरर: ' + data.error;
                    if (data.body) responseContent.textContent += '\nडिटेल्स: ' + data.body;
                    responseContent.className = 'response-content error-msg';
                } else {
                    responseContent.textContent = data.text || JSON.stringify(data, null, 2);
                    responseContent.className = 'response-content success-msg';
                }
            } catch (e) {
                responseContent.textContent = 'नेटवर्क एरर: ' + e.message;
                responseContent.className = 'response-content error-msg';
            } finally {
                btn.disabled = false;
                btn.textContent = 'भेजें';
            }
        }
        
        // एंटर की से सबमिट
        document.getElementById('messageInput').addEventListener('keypress', function(e) {
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                sendMessage();
            }
        });
        
        // पेज लोड पर स्टेटस चेक
        checkStatus();
        setInterval(checkStatus, 30000);
    </script>
</body>
</html>"""


async def init_browser():
    """Playwright ब्राउज़र इनिशियलाइज़ करें"""
    global _browser, _playwright, _browser_init_error
    try:
        _playwright = await async_playwright().start()
        # Chromium executable खोजें
        chromium_executable = None
        import glob
        search_paths = [
            os.path.join(CHROMIUM_PATH, "chromium-*/chrome-linux/chrome"),
            os.path.join(CHROMIUM_PATH, "chromium-*/chrome-linux/chrome-headless-shell"),
            "/root/.cache/ms-playwright/chromium-*/chrome-linux/chrome",
            os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux/chrome"),
        ]
        for path_pattern in search_paths:
            matches = glob.glob(path_pattern)
            if matches:
                chromium_executable = matches[0]
                break

        launch_options = {
            "headless": True,
            "args": [
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-accelerated-2d-canvas",
                "--no-first-run",
                "--no-zygote",
                "--disable-gpu",
                "--disable-web-security",
                "--disable-features=IsolateOrigins,site-per-process",
            ],
        }
        if chromium_executable:
            launch_options["executablePath"] = chromium_executable

        _browser = await _playwright.chromium.launch(**launch_options)
        _browser_ready.set()
        _browser_init_error = None
        print(f"[Browser] Chromium ब्राउज़र सफलतापूर्वक शुरू हुआ", flush=True)
    except Exception as e:
        _browser_init_error = str(e)
        print(f"[Browser] स्टार्टअप एरर: {e}", flush=True)


async def get_browser():
    """ब्राउज़र इंस्टेंस प्राप्त करें, अगर नहीं है तो शुरू करें"""
    global _browser
    if _browser is None:
        await init_browser()
    return _browser


async def send_message_via_browser(message, model="ashura-v1"):
    """
    रियल ब्राउज़र का उपयोग करके मैसेज भेजें।
    
    यह फंक्शन:
    1. नया ब्राउज़र कॉन्टेक्स्ट बनाता है
    2. ashuraai.site/chat पर जाता है (चैलेंज ऑटोमैटिकली हल होता है)
    3. पेज के अंदर से fetch का उपयोग करके API कॉल करता है
    4. SSE रिस्पॉन्स पढ़ता है और टेक्स्ट निकालता है
    """
    browser = await get_browser()
    
    if browser is None:
        raise Exception(f"ब्राउज़र उपलब्ध नहीं है: {_browser_init_error}")
    
    context = await browser.new_context(
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        viewport={"width": 1920, "height": 1080},
        locale="en-US",
        timezone_id="Asia/Kolkata",
    )
    
    page = await context.new_page()
    
    try:
        # चैट पेज पर जाएं - यह KPSDK चैलेंज को ट्रिगर करेगा
        await page.goto("https://www.ashuraai.site/chat", wait_until="networkidle", timeout=30000)
        
        # चैलेंज सॉल्व होने के लिए थोड़ा इंतजार करें
        await page.wait_for_timeout(3000)
        
        # पेज के अंदर से फेच करें - ब्राउज़र ऑटोमैटिकली x-is-human हेडर शामिल करेगा
        result = await page.evaluate("""async (msg, model) => {
            const response = await fetch('https://www.ashuraai.site/api/chat/stream', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Accept': 'text/event-stream',
                    'X-Folio-Request': 'workspace',
                    'Origin': 'https://www.ashuraai.site',
                    'Referer': 'https://www.ashuraai.site/chat',
                    'x-path': '/api/chat/stream',
                    'x-method': 'POST',
                },
                body: JSON.stringify({
                    turns: [{ role: 'user', text: msg, images: [] }],
                    model: model,
                    output: 8192,
                    context: 'You are a helpful assistant.',
                    conversationId: null,
                    requestId: 'browser-' + Date.now(),
                    calculator: true,
                    thinking: false,
                    web: false,
                }),
            });
            
            if (!response.ok) {
                return { error: 'HTTP ' + response.status, body: await response.text() };
            }
            
            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let fullText = '';
            let events = [];
            
            while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                
                const chunk = decoder.decode(value, { stream: true });
                const lines = chunk.split('\\n');
                
                for (const line of lines) {
                    if (line.startsWith('data: ')) {
                        try {
                            const data = JSON.parse(line.slice(6));
                            events.push(data);
                            if (data.type === 'text_delta' && data.text) {
                                fullText += data.text;
                            }
                            if (data.type === 'message_end') {
                                return { text: fullText, events: events };
                            }
                            if (data.type === 'error') {
                                return { error: data.text || 'Upstream error', events: events };
                            }
                        } catch (e) {
                            // गैर-JSON डेटा लाइन्स को छोड़ दें
                        }
                    }
                }
            }
            
            return { text: fullText, events: events };
        }""", message, model)
        
        return result
        
    finally:
        await context.close()


@app.route('/')
def index():
    """लाइव टेस्टिंग पेज सर्व करें"""
    return render_template_string(HTML_PAGE)


@app.route('/api/health')
def health():
    """हेल्थ चेक एंडपॉइंट"""
    return jsonify({
        'status': 'ok',
        'browser_ready': _browser_ready.is_set(),
        'browser_error': _browser_init_error,
        'backend': 'playwright-chromium'
    })


@app.route('/api/chat', methods=['POST'])
def api_chat():
    """चैट एंडपॉइंट - Playwright ब्राउज़र के माध्यम से मैसेज भेजें"""
    data = request.get_json(silent=True) or {}
    message = data.get('message', '').strip()
    model = data.get('model', 'ashura-v1')
    
    if not message:
        return jsonify({'error': 'मैसेज ज़रूरी है'}), 400
    
    try:
        # एसिंक ब्राउज़र फंक्शन को सिंक फ्लास्क रिक्वेस्ट में चलाएं
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        result = loop.run_until_complete(send_message_via_browser(message, model))
        loop.close()
        
        return jsonify(result)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


if __name__ == '__main__':
    # बैकग्राउंड में ब्राउज़र इनिशियलाइज़ करें
    def init_browser_thread():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(init_browser())
        loop.close()
    
    t = threading.Thread(target=init_browser_thread, daemon=True)
    t.start()
    
    port = int(os.environ.get('PORT', 5000))
    print(f"[Server] लाइव टेस्टिंग पेज: http://0.0.0.0:{port}/", flush=True)
    print(f"[Server] API एंडपॉइंट: http://0.0.0.0:{port}/api/chat", flush=True)
    
    app.run(host='0.0.0.0', port=port, debug=False)

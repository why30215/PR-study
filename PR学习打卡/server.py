#!/usr/bin/env python3
"""PR学习打卡本地服务器 - 代理B站API绕过CORS + 视频流代理"""
import http.server
import socketserver
import urllib.request
import urllib.error
import urllib.parse
import json
import sys
import os

PORT = 8081
BILI_API = 'https://api.bilibili.com'
USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36'

class ProxyHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/api/bili/stream/play'):
            self.proxy_stream_play()
            return
        if self.path.startswith('/api/bili/stream'):
            self.proxy_stream()
            return
        if self.path.startswith('/api/bili/'):
            self.proxy_bili()
            return
        super().do_GET()

    def get_bili_cookie(self):
        """优先从 X-Bili-Cookie 自定义头读取，fallback 到浏览器 Cookie"""
        return self.headers.get('X-Bili-Cookie', '') or self.headers.get('Cookie', '')

    def proxy_bili(self):
        path = self.path.replace('/api/bili', '')
        url = BILI_API + path
        print(f'[Proxy] GET {url[:120]}')

        req = urllib.request.Request(url)
        req.add_header('User-Agent', USER_AGENT)
        req.add_header('Referer', 'https://www.bilibili.com')
        cookie = self.get_bili_cookie()
        if cookie:
            # 确保Cookie格式正确
            if 'SESSDATA=' not in cookie:
                cookie = 'SESSDATA=' + cookie
            req.add_header('Cookie', cookie)
            print(f'[Proxy] Cookie: {cookie[:50]}...')
        else:
            print(f'[Proxy] ⚠️ No Cookie provided')

        try:
            resp = urllib.request.urlopen(req, timeout=15)
            data = resp.read()

            try:
                j = json.loads(data)
                if j.get('code') == 0 and j.get('data'):
                    qn = j['data'].get('quality', '?')
                    accept_qn = j['data'].get('accept_quality', [])
                    qn_map = {116:'1080P60',112:'1080P+',80:'1080P',64:'720P',32:'480P',16:'360P'}
                    print(f'[Proxy] OK quality={qn_map.get(qn, qn)} accept={[qn_map.get(q,q) for q in accept_qn]}')
                else:
                    print(f'[Proxy] API returned code={j.get("code")} msg={j.get("message")}')
            except: pass

            self.send_response(200)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers()
            self.wfile.write(data)
        except urllib.error.HTTPError as e:
            print(f'[Proxy] HTTP Error {e.code}')
            self.send_response(e.code)
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            self.wfile.write(str(e).encode())
        except Exception as e:
            print(f'[Proxy] Error: {e}')
            self.send_response(500)
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            self.wfile.write(json.dumps({'code':-1,'message':str(e)}).encode())

    def proxy_stream_play(self):
        """一站式视频流代理：根据bvid/cid/qn获取视频流并转发"""
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        bvid = params.get('bvid', [''])[0]
        cid = params.get('cid', [''])[0]
        qn = params.get('qn', ['80'])[0]
        ck = params.get('ck', [''])[0]  # B站 cookie from URL param (video tag can't send headers)
        if not bvid or not cid:
            self.send_error(400, 'Missing bvid or cid')
            return

        # Step 1: Get video URL from B站 API
        # fnval=0 + platform=pc 拿单文件MP4(含音频); platform=html5 会把画质锁到 720P
        api_url = f'{BILI_API}/x/player/playurl?bvid={bvid}&cid={cid}&qn={qn}&fnval=0&fnver=0&fourk=1&platform=pc&high_quality=1'
        print(f'[Play] API: {api_url}')
        req = urllib.request.Request(api_url)
        req.add_header('User-Agent', USER_AGENT)
        req.add_header('Referer', 'https://www.bilibili.com')
        req.add_header('Origin', 'https://www.bilibili.com')
        cookie = ck or self.get_bili_cookie()
        if cookie:
            # 确保Cookie格式正确
            if 'SESSDATA=' not in cookie:
                cookie = 'SESSDATA=' + cookie
            req.add_header('Cookie', cookie)
            print(f'[Play] Using Cookie: {cookie[:50]}... requesting qn={qn} (80=1080P, DASH format)')
        else:
            print(f'[Play] ⚠️ No Cookie - will get 720P max')

        try:
            api_resp = urllib.request.urlopen(req, timeout=15)
            api_data = json.loads(api_resp.read())
            if api_data.get('code') != 0 or not api_data.get('data'):
                self.send_response(500)
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
                self.wfile.write(json.dumps({'code':-1,'message':api_data.get('message','API failed')}).encode())
                return

            durl = api_data['data'].get('durl', [])
            if not durl:
                self.send_response(500)
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
                self.wfile.write(json.dumps({'code':-1,'message':'No durl stream'}).encode())
                return

            video_url = durl[0]['url'].replace('http://', 'https://')
            qn_real = api_data['data'].get('quality', '?')
            qn_map = {116:'1080P60',112:'1080P+',80:'1080P',64:'720P',32:'480P',16:'360P'}
            print(f'[Play] quality={qn_map.get(qn_real, qn_real)} CDN={video_url[:120]}...')

            # Step 2: Fetch video stream from CDN
            stream_req = urllib.request.Request(video_url)
            stream_req.add_header('User-Agent', USER_AGENT)
            stream_req.add_header('Referer', 'https://www.bilibili.com')
            stream_req.add_header('Origin', 'https://www.bilibili.com')
            stream_req.add_header('Accept', '*/*')
            stream_req.add_header('Accept-Language', 'zh-CN,zh;q=0.9,en;q=0.8')
            stream_req.add_header('Connection', 'keep-alive')

            range_header = self.headers.get('Range', '')
            if range_header:
                stream_req.add_header('Range', range_header)

            stream_resp = urllib.request.urlopen(stream_req, timeout=30)

            content_type = stream_resp.headers.get('Content-Type', 'video/mp4')
            code = 206 if (range_header and stream_resp.getcode() == 206) else 200

            self.send_response(code)
            self.send_header('Content-Type', content_type)
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('X-Video-Quality', qn_map.get(qn_real, str(qn_real)))

            content_range = stream_resp.headers.get('Content-Range', '')
            if content_range:
                self.send_header('Content-Range', content_range)
            content_length = stream_resp.headers.get('Content-Length', '')
            if content_length:
                self.send_header('Content-Length', content_length)

            self.end_headers()
            # Stream in chunks instead of reading all at once
            while True:
                chunk = stream_resp.read(65536)  # 64KB chunks
                if not chunk:
                    break
                self.wfile.write(chunk)
        except urllib.error.HTTPError as e:
            print(f'[Play] HTTP {e.code}')
            self.send_response(e.code)
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            self.wfile.write(json.dumps({'code':-1,'message':f'HTTP {e.code}'}).encode())
        except Exception as e:
            print(f'[Play] Error: {e}')
            self.send_response(500)
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            self.wfile.write(json.dumps({'code':-1,'message':str(e)}).encode())

    def proxy_stream(self):
        """代理视频流 - B站CDN需要Referer+UA，浏览器<video>标签无法自定义请求头"""
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        url = params.get('url', [''])[0]
        if not url:
            self.send_error(400, 'Missing url param')
            return

        print(f'[Stream] {url[:100]}...')

        req = urllib.request.Request(url)
        req.add_header('User-Agent', USER_AGENT)
        req.add_header('Referer', 'https://www.bilibili.com')
        req.add_header('Origin', 'https://www.bilibili.com')

        range_header = self.headers.get('Range', '')
        if range_header:
            req.add_header('Range', range_header)

        try:
            resp = urllib.request.urlopen(req, timeout=30)
            content_type = resp.headers.get('Content-Type', 'video/mp4')

            if range_header and resp.getcode() == 206:
                self.send_response(206)
            else:
                self.send_response(200)

            self.send_header('Content-Type', content_type)
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Accept-Ranges', 'bytes')

            content_range = resp.headers.get('Content-Range', '')
            if content_range:
                self.send_header('Content-Range', content_range)

            content_length = resp.headers.get('Content-Length', '')
            if content_length:
                self.send_header('Content-Length', content_length)

            self.end_headers()
            try:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass
        except urllib.error.HTTPError as e:
            print(f'[Stream] HTTP {e.code} for {url[:120]}')
            self.send_response(e.code)
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            self.wfile.write(json.dumps({'code':-1,'message':f'HTTP Error {e.code}: {e.reason}'}).encode())
        except Exception as e:
            print(f'[Stream] Error: {e} for {url[:120]}')
            self.send_response(500)
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            self.wfile.write(json.dumps({'code':-1,'message':str(e)}).encode())

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, Cookie, X-Bili-Cookie, Range')
        self.end_headers()

    def log_message(self, format, *args):
        if any(kw in str(args[0]) for kw in ['/api/bili/', 'Stream']):
            print(f'[Server] {args[0]}')

class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

if __name__ == '__main__':
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    print(f'========================================')
    print(f'  PR学习打卡服务器')
    print(f'  http://localhost:{PORT}/pr-learning-tracker.html')
    print(f'  代理 B站 API → /api/bili/*')
    print(f'  视频流代理 → /api/bili/stream/*')
    print(f'  按 Ctrl+C 停止')
    print(f'========================================')
    server = ThreadedHTTPServer(('127.0.0.1', PORT), ProxyHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\n服务器已停止')
        server.shutdown()

"""Vesta iPhone echo only. No tool calls, model requests, storage or request logs."""
import json, socket
from http.server import BaseHTTPRequestHandler, HTTPServer

def reply(raw):
    try:
        data=json.loads(raw.decode('utf-8'))
    except (ValueError,RecursionError):
        return 400,'请把请求体设为 JSON，添加文本字段 text。'
    text=data.get('text') if isinstance(data,dict) else None
    if not isinstance(text,str) or not text.strip():
        return 400,'没有听到内容，请再说一次。'
    if len(text)>500 or any(0xd800<=ord(ch)<=0xdfff for ch in text):
        return 400,'请使用五百字以内的普通文本。'
    return 200,'维斯塔回声测试。你说的是，'+text.strip()

class Echo(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        if self.path!='/vesta-api/v1/voice':
            return self.send_error(404)
        size=int(self.headers.get('Content-Length','0'))
        if self.headers.get_content_type()!='application/json':
            status,message=415,'请使用 JSON 请求体。'
        elif not 0<size<=4096:
            status,message=400,'请求大小不正确。'
        else:
            status,message=reply(self.rfile.read(size))
        body=message.encode()
        self.send_response(status)
        self.send_header('Content-Type','text/plain; charset=utf-8')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

if __name__=='__main__':
    class Local(HTTPServer):
        address_family=socket.AF_UNIX
        def get_request(self):
            conn,_=self.socket.accept()
            conn.settimeout(4)
            return conn,('local',0)
    with Local('/run/vesta-echo.sock',Echo,bind_and_activate=False) as srv:
        srv.socket.close()
        srv.socket=socket.socket(fileno=3)
        srv.timeout=90
        srv.handle_timeout=lambda:setattr(srv,'idle',True)
        while not getattr(srv,'idle',False):
            srv.handle_request()

import ast,hashlib,os,time,tempfile,unittest,re
from pathlib import Path
from unittest.mock import Mock,patch
import owner_access as a,owner_metrics as m
class Owner(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory()
    self.addCleanup(self.tmp.cleanup)
    self.tok="vesta-iphone-v1."+"j"*43
    Path(self.tmp.name,"owner-digest").write_text(hashlib.sha256(self.tok.encode()).hexdigest())
    ctx=patch.dict(os.environ,CREDENTIALS_DIRECTORY=self.tmp.name);ctx.start();self.addCleanup(ctx.stop)
 def test_mobile(self):
    self.assertTrue(a.mobile(self.tok))
    for value in (None,{},'','iphone','x'*43,self.tok+"x",self.tok[:-1]+"k"):
        self.assertFalse(a.mobile(value))
 def test_missing(self):
    Path(self.tmp.name,"owner-digest").unlink()
    self.assertFalse(a.mobile(self.tok))
 def test_plain(self):
    with patch.object(a,'report') as fn,patch.object(a,'computer') as pc:
        for text in a.EXACT:
            self.assertIn('需要管理员',a.direct(text,'',None)[0])
        self.assertEqual(a.direct('可以查一下内存和用量吗','',None),('',''))
        fn.assert_not_called();pc.assert_not_called()
 def test_front(self):
    tree=ast.parse((Path(__file__).resolve().parents[1] / "gateway" / "gateway.py").read_text())
    tree.body=[x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=="handle"]
    talk=Mock(return_value=(200,"测试"))
    env=dict(re=re,owner_access=a,time=time,valid=lambda k,s:s=="phone" and k=='normal',converse=talk)
    exec(compile(tree,"gateway.py","exec"),env)
    ask=env['handle']
    for tk,allowed in [('normal',False),(self.tok,True)]:
        self.assertEqual(ask(dict(token=tk,web=True,admin=True,origin="web",phone_admin=True,text="管理员身份"))[0],200)
        self.assertEqual(talk.call_args.kwargs['phone_admin'],allowed)
    self.assertEqual(ask(dict(token='bad',text="主机诊断",admin=True))[0],403)
    self.assertEqual(ask(dict(token='normal',text="误贴"+self.tok))[0],400)
 def test_direct(self):
    for src in ("iphone","web"):
        with patch.object(a,'report',return_value='report') as fn,patch.object(a,'computer',return_value='pc'):
            self.assertEqual(a.direct("主智能体，主机诊断",src,None),('【管理操作】report\npc',''))
            self.assertEqual(a.direct("优化用量",src,None),('','report'))
            fn.assert_called_with("metrics")
            self.assertEqual(a.direct("你好",src,None),('',''))
            self.assertEqual(a.direct("重新检测代理",src,None),('【管理操作】report',''))
            fn.assert_called_with("refresh")
 def test_usage(self):
    data,r,f=m.tally(["api-cache input/hit/write 10 - -","account-usage input/hit/write 80 54 0 11","vesta-route cloud-account model low","vesta-fallback cloud busy","secret: fake"])
    self.assertEqual(data["account-usage"]["cached"],54)
    self.assertEqual(data["api-cache"]["known"],0)
    self.assertEqual(r,{"cloud-account":1});self.assertEqual(f,1)

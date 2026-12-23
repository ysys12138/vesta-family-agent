import unittest,time,json,re,ast
from pathlib import Path
from unittest.mock import Mock
import webadmin,layered,supervision
class Wait(unittest.TestCase):
 def test_web(self):
    a=webadmin.Admin.__new__(webadmin.Admin)
    a.check=Mock(return_value=True)
    talk=Mock(return_value=(200,"主智能体正在处理，编号22。稍后说「上报结果22」查看。"))
    view=Mock(side_effect=[{},{"ticket":22},{"answer":"完成"}])
    ask=lambda x:a.dispatch({},x,view,talk)[1]
    t=ask(dict(op="chat",text="主智能体，"+"测试"*3000))
    self.assertEqual(t,{"ticket":22})
    self.assertEqual(ask(dict(op="result",**t)),t)
    self.assertEqual(ask(dict(op="result",**t)),{"answer":"完成"})
    talk.assert_called_once()
    a.check.return_value=None
    self.assertEqual(a.dispatch({},dict(op="result",ticket=22),view,talk)[0],401)
 def test_phone(self):
    tree=ast.parse((Path(__file__).resolve().parents[1] / "gateway" / "gateway.py").read_text())
    tree.body=[x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=="handle"]
    talk=Mock(return_value=(200,"主智能体正在处理，编号55。"))
    import owner_access
    env=dict(owner_access=owner_access,re=re,time=Mock(monotonic=lambda:1),valid=lambda k,s:s=="phone",converse=talk,mind_call=Mock(side_effect=[{"ticket":55},{"answer":"结果"}]))
    exec(compile(tree,"gateway.py","exec"),env)
    self.assertEqual(env["handle"]({"text":"主智能体，test"}),(200,"结果"))
    talk.assert_called_once()
 def test_context(self):
    config=layered.DEFAULTS
    history=[dict(id=i,time='today',source='web',question='题'*1000,answer='答'*2000) for i in range(135)]
    self.assertEqual(len(layered.context(history,config)['近期对话']),135)
    history=history*3
    loaded=layered.context(history,config)
    self.assertLess(len(loaded['近期对话']),405)
    self.assertEqual(loaded["近期对话"][-1][0],134)
    self.assertLessEqual(layered.tokens(layered.compact(loaded)),840000)

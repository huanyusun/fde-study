import sys
from pathlib import Path
sys.path.insert(0, 'platform')
from fde_product.actions import ActionError
from fde_product.w05.registry import product_extension
from fde_product.w06.recording import RecordingModel

home = Path(sys.argv[1]).resolve()
model = RecordingModel(sys.argv[2], plan=['final', 'final'])
agent_class, extension = product_extension(home)
agent = agent_class(home, model, **extension)
try:
    print(agent.run('会话占位', 'cross-user-test', identity=sys.argv[3]).get('status'))
    try:
        agent.run('续聊占位', 'cross-user-test', identity=sys.argv[4])
        print('没有被拒绝')
    except ActionError as error:
        print(error.code)
finally:
    agent.close()

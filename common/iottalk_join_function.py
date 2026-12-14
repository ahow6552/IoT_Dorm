# IoTtalk join function for Join 2 (DormMeter.Balance-I -> DormLineBot.Msg-O).
# Paste the run() function below into the IoTtalk function editor and attach it to that join.
# It marks low balances so the LINE bot knows when to warn; without it the bot uses LOW_BALANCE from .env.

def run(*args):
    import json
    msg = json.loads(args[0])
    if msg.get('ok'):
        msg['low'] = msg['balance'] < 100
    return json.dumps(msg)

import json
from server.server_app import CaroServer

if __name__ == "__main__":
    with open("config.json", "r", encoding="utf-8") as f:
        cfg = json.load(f)
    server = CaroServer(host=cfg["server_host"], port=cfg["port"])
    server.start()
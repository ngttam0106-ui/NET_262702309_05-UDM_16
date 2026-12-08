import json
from client.client_app import CaroClientApp
from client.lobby_scene import LobbyScene

if __name__ == "__main__":
    with open("config.json", "r", encoding="utf-8") as f:
        cfg = json.load(f)
    app = CaroClientApp(host=cfg["client_connect_host"], port=cfg["port"])
    app.change_scene(LobbyScene(app))
    app.run()
# StockMan

A metal stock list for the workshop, in millimetres. Enter a part's finished size to see which pieces it can be cut from, mark pieces as used, log saw cuts, and keep numbered bars, plates and offcuts.

It's one page and a small Python server (3.9 or newer, nothing to install). It works without internet.

![The list searched for a 110 × 60 × 25 mm part, with a drawing of the part inside each piece that fits](docs/screenshot.png)

## Install (Linux with systemd)

```sh
./install.sh
```

StockMan then runs at `http://<computer>.local:8321`, or at the computer's IP address. For another port, run `./install.sh 9000`.

To have it start at boot, before anyone logs in:

```sh
sudo loginctl enable-linger "$USER"
```

If the computer has the ufw firewall on, let the home network in (use your own network's range):

```sh
sudo ufw allow from 192.168.0.0/16 to any port 8321 proto tcp
```

**There's no login.** Anyone on the network can view and change the list. Don't forward the port to the internet.

## Your data

The list is in `~/.local/share/stockman/stock.json`. Before each day's first change, a copy goes into `backups/` beside it, and the last 30 are kept. None of it is in this repo.

To restore a backup, stop the service, copy the backup over `stock.json`, and start it again:

```sh
systemctl --user stop stockman
```

```sh
systemctl --user start stockman
```

To move to another computer, clone this repo there, copy `stock.json` into the same folder, and run `./install.sh`.

## Update

```sh
git pull && systemctl --user restart stockman
```

## Files

- `index.html`: the whole page.
- `local.js`: the database calls the page makes, answered by this server.
- `server.py`: serves the page and saves the list.
- `test_server.py`: run with `python3 -m unittest`.

## Credits

StockMan's look owes its heritage to [Spoolman](https://github.com/Donkie/Spoolman), the 3D-printer filament tracker.

## AI
Fair warning, heavily Clauded. But tested and reviewed and seems to work well. If you find probs let me know by submitting an issue or doing a PR. 

## Licence

[MIT](LICENSE)

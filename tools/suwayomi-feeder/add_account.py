"""Create a Suwayomi account and have the feeder watch it. Run on the VM, from anywhere."""

import getpass
import json
import os
import subprocess
import sys
import urllib.request

URL = "http://192.168.1.201:4567/api/graphql"
STACK = os.path.expanduser("~/stacks/suwayomi")
LOGIN = "mutation($u:String!,$p:String!){login(input:{username:$u,password:$p}){accessToken}}"


def gql(query, variables=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    body = json.dumps({"query": query, "variables": variables}).encode()
    with urllib.request.urlopen(urllib.request.Request(URL, body, headers), timeout=60) as response:
        reply = json.load(response)
    if reply.get("errors"):
        sys.exit("Refused by Suwayomi: " + reply["errors"][0]["message"].splitlines()[0])
    return reply["data"]


def read(name):
    try:
        with open(os.path.join(STACK, name)) as file:
            return file.read()
    except FileNotFoundError:
        return ""


def value(text, key):
    return next(line.split(key, 1)[1].strip() for line in text.splitlines() if key in line)


def main():
    admin = value(read("compose.yaml"), "AUTH_USERNAME:")
    token = gql(LOGIN, {"u": admin, "p": value(read(".env"), "AUTH_PASSWORD=")})["login"]["accessToken"]

    user = input("New account login: ").strip()
    password = getpass.getpass("Password (no commas): ")
    if not user or not password or ":" in user or "," in user + password:
        sys.exit("Login and password are required, without commas, and no ':' in the login.")
    if getpass.getpass("Password again: ") != password:
        sys.exit("The passwords differ.")

    gql(
        "mutation($u:String!,$p:String!){register(input:{username:$u,password:$p}){clientMutationId}}",
        {"u": user, "p": password},
        token,
    )
    print(f"Account {user} created.")

    theirs = gql(LOGIN, {"u": user, "p": password})["login"]["accessToken"]
    gql(
        "mutation{setUserSettings(input:{userSettings:{autoDownloadNewChapters:true,"
        "excludeEntryWithUnreadChapters:false,excludeUnreadChapters:false,"
        "excludeNotStarted:false}}){clientMutationId}}",
        token=theirs,
    )

    entries = read("feeder.env").strip().removeprefix("FEEDER_ACCOUNTS=").split(",")
    entries = [e for e in entries if e and e != "name:password" and not e.startswith(user + ":")]
    path = os.path.join(STACK, "feeder.env")
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
        file.write("FEEDER_ACCOUNTS=" + ",".join(entries + [f"{user}:{password}"]) + "\n")
    subprocess.run(["docker", "compose", "up", "-d"], cwd=STACK, check=True)
    print("The downloader now watches this account too.")


if __name__ == "__main__":
    main()

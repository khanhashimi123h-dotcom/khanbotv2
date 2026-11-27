from khan_bot.config import ConfigError

if __name__ == "__main__":
    try:
        from khan_bot.app import main
        main()
    except ConfigError as e:
        print("\n❌ " + str(e) + "\n")
        raise SystemExit(1)

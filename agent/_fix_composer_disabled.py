from pathlib import Path
p = Path("web/src/App.tsx")
t = p.read_text(encoding="utf-8")
t = t.replace(
    'disabled={sending || (!activeSessionId && mode === "chat")}',
    "disabled={sending}",
)
# Fix Enter on home: create+send like the button
old = '''          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              if (!activeSessionId) {
                onNewChat().then(() => {});
                return;
              }
              onSend();
            }
          }}'''
# Use a data attribute trick - instead call same as button via form - simpler: leave Enter to call onSend only if session, else ignore and user clicks send
# Actually wire Enter to click send path - extract is hard. Make Enter trigger the send button logic by using document - simpler fix:
new = '''          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              if (activeSessionId) onSend();
              else {
                const btn = (e.currentTarget.parentElement?.parentElement?.querySelector(
                  "button[title=\\"Send\\"]"
                ) as HTMLButtonElement | null);
                btn?.click();
              }
            }
          }}'''
if old in t:
    t = t.replace(old, new, 1)
    print("enter fixed")
else:
    print("enter block not exact; disabled fix only")
p.write_text(t, encoding="utf-8")

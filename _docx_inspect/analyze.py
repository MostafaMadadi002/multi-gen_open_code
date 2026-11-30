import re

xml = open(r"C:\Users\Mostafa_Madadi\Desktop\multi gen\_docx_inspect\telegram\word\document.xml", encoding="utf-8").read()
print("len", len(xml))
print("drawings", xml.count("<w:drawing>"))
print("background", "w:background" in xml)
print("sect count", xml.count("<w:sectPr"))

for i, m in enumerate(re.finditer(r"<w:sectPr[\s\S]*?</w:sectPr>", xml)):
    s = re.sub(r"\s+", " ", m.group(0))
    print("--- SECT", i, "at", m.start())
    print(s)
    print()

fills = set(re.findall(r'w:fill="([0-9A-Fa-f]{3,8})"', xml))
print("fills", fills)

# text sample: strip tags roughly for headings
text = re.sub(r"<w:tab[^/]*/>", "\t", xml)
text = re.sub(r"</w:p>", "\n", text)
text = re.sub(r"<[^>]+>", "", text)
text = re.sub(r"\n+", "\n", text)
lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
print("--- TEXT LINES", len(lines))
for ln in lines[:80]:
    print(ln[:160])
print("--- LAST LINES ---")
for ln in lines[-20:]:
    print(ln[:160])

import json, urllib.request
# find a short session and try prompt schema - first GET openapi or just inspect error
sid='ses_e0cef5b3cffe0Q1RM4ixxJOA11'
# don't send real prompt; OPTIONS or empty POST to see
for path in [f'/session/{sid}/prompt', f'/session/{sid}/message']:
  try:
    req=urllib.request.Request('http://127.0.0.1:4096'+path, data=b'{}', headers={'Content-Type':'application/json'}, method='POST')
    urllib.request.urlopen(req, timeout=10)
  except Exception as e:
    print(path, type(e).__name__, getattr(e,'code',None), getattr(e,'read',lambda:b'')()[:300] if hasattr(e,'read') else e)

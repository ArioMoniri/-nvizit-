import sys, re
p = sys.argv[1]; s = open(p).read()
i = s.index('test("(d) a late reading after moving on is dropped"')
head, d = s[:i], s[i:]
end = d.index('\n    });\n') + len('\n    });\n')
body, tail = d[:end], d[end:]
click = 'await dock(page).getByRole("button", { name: /Batma/ }).click();'
assert click in body
body = body.replace(click, click + '\n      const vkT0 = Date.now();', 1)
poll = 'await expect.poll(() => api.posts("/answers").length, { timeout: 15_000 }).toBe(1);'
assert poll in body
body = body.replace(poll, 'try { ' + poll + ' } finally { console.log(`VKD-TAP ${size.name} ms=${Date.now() - vkT0} posts=${JSON.stringify(api.posts("/answers"))}`); }', 1)
fin = 'expect(api.posts("/answers").map('
assert fin in body
body = body.replace(fin, 'console.log(`VKD-LATE ${size.name} answers=${api.posts("/answers").length} posts=${JSON.stringify(api.posts("/answers"))} interpret=${api.posts("/interpret").length}`);\n      ' + fin, 1)
open(p, "w").write(head + body + tail)
print("patched", p)

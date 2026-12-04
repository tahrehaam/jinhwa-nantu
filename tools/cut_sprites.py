"""Gemini가 그린 시트(art_src/)에서 하얀 배경을 지우고 캐릭터 머리 30개, 무기 30개를 잘라낸다.

실행:  ../.venv/bin/python tools/cut_sprites.py      (진화난투 폴더에서)
결과:  sprites/heads/01.png … 30.png, sprites/weapons/01.png … 30.png, sprites/manifest.js

- 배경: 테두리에서 이어지는 '거의 흰색' 영역만 지움 (외곽선 안쪽의 흰 털은 그대로 남음)
- 글자(번호·이름)는 작은 조각이라 걸러 냄
- 머리 그림은 얼굴이 아래를 보고 있으니, 게임에서 -90도 돌려 오른쪽(+x)을 보게 씀
- 무기 그림은 손잡이가 아래, 날이 위. 게임에서 +90도 돌려 씀
"""
import os
import json
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "art_src")
OUT = os.path.join(ROOT, "sprites")
HEAD_MAX = 176      # 머리 그림 긴 쪽 픽셀
WEAPON_H = 256      # 무기 그림 세로 픽셀
WHITE_TOL = 60      # 흰 배경으로 볼 색 차이

pygame.init()
pygame.display.set_mode((1, 1))


def background_mask(img):
    """테두리에서 연결된 흰색 영역 = 배경."""
    w, h = img.get_size()
    white = pygame.mask.from_threshold(img, (255, 255, 255, 255), (WHITE_TOL, WHITE_TOL, WHITE_TOL, 255))
    bg = pygame.mask.Mask((w, h))
    step = 6
    seeds = [(x, 0) for x in range(0, w, step)] + [(x, h - 1) for x in range(0, w, step)]
    seeds += [(0, y) for y in range(0, h, step)] + [(w - 1, y) for y in range(0, h, step)]
    for (x, y) in seeds:
        if white.get_at((x, y)) and not bg.get_at((x, y)):
            bg.draw(white.connected_component((x, y)), (0, 0))
    return bg


def components(fg, minimum):
    out = []
    for m in fg.connected_components(minimum=minimum):
        rects = m.get_bounding_rects()
        r = rects[0].unionall(rects[1:]) if len(rects) > 1 else rects[0]
        out.append({"mask": m, "rect": r, "area": m.count()})
    return out


def cut(img, fg, parts, pad=4):
    """여러 조각을 합친 영역을 투명 배경으로 잘라 냄."""
    r = parts[0]["rect"].unionall([p["rect"] for p in parts[1:]]) if len(parts) > 1 else parts[0]["rect"].copy()
    r = r.inflate(pad * 2, pad * 2).clip(img.get_rect())
    m = pygame.mask.Mask(img.get_size())
    for p in parts:
        m.draw(p["mask"], (0, 0))
    sub = img.subsurface(r).copy().convert_alpha()
    mm = pygame.mask.Mask(r.size)
    mm.draw(m, (-r.x, -r.y))
    alpha = mm.to_surface(setcolor=(255, 255, 255, 255), unsetcolor=(255, 255, 255, 0)).convert_alpha()
    sub.blit(alpha, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return sub


def avg_color(surf, region=None):
    w, h = surf.get_size()
    x0, y0, x1, y1 = region or (0, 0, w, h)
    rs = gs = bs = n = 0
    for y in range(y0, y1, 3):
        for x in range(x0, x1, 3):
            c = surf.get_at((x, y))
            if c.a < 200:
                continue
            lum = (c.r + c.g + c.b) / 3
            if lum < 60 or lum > 245:      # 외곽선·하이라이트 제외
                continue
            rs += c.r; gs += c.g; bs += c.b; n += 1
    if not n:
        return "#888888"
    return "#%02x%02x%02x" % (rs // n, gs // n, bs // n)


def scale_to(surf, max_side=None, height=None):
    w, h = surf.get_size()
    k = (height / h) if height else (max_side / max(w, h))
    return pygame.transform.smoothscale(surf, (max(1, round(w * k)), max(1, round(h * k))))


def heads_from(path, first):
    img = pygame.image.load(path).convert_alpha()
    W, H = img.get_size()
    fg = background_mask(img)
    fg.invert()
    comps = components(fg, minimum=60)
    cores = sorted([c for c in comps if c["area"] > W * H * 0.006], key=lambda c: -c["area"])[:10]
    rest = [c for c in comps if c not in cores]
    groups = {id(c): [c] for c in cores}
    for c in rest:      # 떨어져 있는 불꽃·깃털 조각은 가까운 캐릭터에 붙이고, 아래 글자는 버림
        cx, cy = c["rect"].center
        for k in cores:
            box = k["rect"].inflate(60, 40)
            if box.collidepoint(cx, cy) and cy <= k["rect"].bottom + 4:
                groups[id(k)].append(c)
                break
    cores.sort(key=lambda c: (0 if c["rect"].centery < H / 2 else 1, c["rect"].centerx))
    out = []
    for i, k in enumerate(cores):
        s = cut(img, fg, groups[id(k)])
        w, h = s.get_size()
        info = {"color": avg_color(s), "paw": avg_color(s, (0, int(h * 0.8), w, h))}
        s = scale_to(s, max_side=HEAD_MAX)
        name = "%02d.png" % (first + i)
        pygame.image.save(s, os.path.join(OUT, "heads", name))
        info.update({"w": s.get_width(), "h": s.get_height()})
        out.append(info)
    return out


def weapons_from(path, first, flip=()):
    img = pygame.image.load(path).convert_alpha()
    W, H = img.get_size()
    fg = background_mask(img)
    fg.invert()
    label_top = int(H * 0.81)     # 이 아래는 번호·이름 글자
    comps = [c for c in components(fg, minimum=40) if c["rect"].bottom < label_top]
    # 큰 조각 하나 = 무기 하나 (무기는 외곽선으로 이어져 있음). 작은 조각(여우불 등)은 가로로 가장 가까운 무기에 붙임
    cores = [{"parts": [c], "rect": c["rect"].copy()} for c in comps if c["area"] > 2000]
    for c in comps:
        if c["area"] > 2000:
            continue
        k = min(cores, key=lambda k: abs(k["rect"].centerx - c["rect"].centerx))
        k["parts"].append(c)
        k["rect"] = k["rect"].union(c["rect"])
    cores.sort(key=lambda k: k["rect"].centerx)
    out = []
    for i, k in enumerate(cores):
        s = cut(img, fg, k["parts"])
        if (first + i) in flip:
            s = pygame.transform.flip(s, False, True)
        s = scale_to(s, height=WEAPON_H)
        name = "%02d.png" % (first + i)
        pygame.image.save(s, os.path.join(OUT, "weapons", name))
        out.append({"w": s.get_width(), "h": s.get_height()})
    return out


def main():
    os.makedirs(os.path.join(OUT, "heads"), exist_ok=True)
    os.makedirs(os.path.join(OUT, "weapons"), exist_ok=True)
    heads = []
    for f, first in (("jn_heads_01-10.png", 1), ("jn_heads_11-20.png", 11), ("jn_heads_21-30.png", 21)):
        got = heads_from(os.path.join(SRC, f), first)
        print(f, "->", len(got), "heads")
        heads += got
    weapons = []
    for f, first, flip in (("jn_weapons_01-15.png", 1, (8,)), ("jn_weapons_16-30.png", 16, ())):
        got = weapons_from(os.path.join(SRC, f), first, flip)
        print(f, "->", len(got), "weapons")
        weapons += got
    with open(os.path.join(OUT, "manifest.js"), "w", encoding="utf-8") as fp:
        fp.write("// tools/cut_sprites.py 가 만든 파일 (손으로 고치지 말 것)\n")
        fp.write("window.SPRITE_INFO = " + json.dumps({"heads": heads, "weapons": weapons}, ensure_ascii=False) + ";\n")
    print("heads", len(heads), "weapons", len(weapons))


if __name__ == "__main__":
    main()

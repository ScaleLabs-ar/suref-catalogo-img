#!/usr/bin/env python3
"""
Suref - catalogo de Meta brandeado.

Lee la tienda publica (suref.com.ar, Tiendanube 7655939), hornea el marco sobre
cada foto y escribe el feed que Meta relee cada hora.

No usa la API de Tiendanube: no tenemos token para esta tienda. Todo sale del
sitemap y de las fichas publicas, igual que en Plyrap.

Salidas (se publican por GitHub Pages):
    img/<sha1(url)[:16]>.jpg   una por foto unica
    index.json                 hashes disponibles, para no dejar huecos
    feed_brandeado.csv         el feed que lee Meta

Idempotente: el nombre del archivo es el hash de la URL original mas la clave
del marco, asi que una foto que no cambio no se vuelve a bajar ni a procesar.

REGLA (ya nos costo caro en Euromaglia): si cambia el ARTE del marco, hay que
cambiar tambien su CLAVE en MARCOS. Con el archivo nuevo y la clave vieja, el
horneado encuentra el destino y devuelve "ya estaba".
"""
import csv, hashlib, io, json, os, re, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from PIL import Image

TIENDA   = "https://suref.com.ar"
SITEMAP  = TIENDA + "/sitemap.xml"
MARCOS   = {"v3": "marco_suref_v3.png"}   # clave -> archivo
MARCO    = "v3"
LIENZO, TOP, BOT = 1080, 185, 950         # banda libre entre la barra y el pie
DIR      = os.path.dirname(os.path.abspath(__file__))
IMG      = os.path.join(DIR, "img")
BASE_URL = "https://scalelabs-ar.github.io/suref-catalogo-img"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"}


def bajar(url, intentos=4):
    for i in range(intentos):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
        except Exception:
            if i == intentos - 1:
                raise
            time.sleep(1.5 * (i + 1))


def texto(url):
    return bajar(url).decode("utf-8", "replace")


def https(u):
    if not u:
        return ""
    if u.startswith("//"):
        return "https:" + u
    return u.replace("http://", "https://", 1)


def slug(url, marco):
    return hashlib.sha1(f"{url}|{marco}".encode()).hexdigest()[:16]


# ----------------------------------------------------------------- leer tienda

def fichas():
    locs = re.findall(r"<loc>([^<]+)</loc>", texto(SITEMAP))
    return sorted({l for l in locs if "/productos/" in l and l.rstrip("/").count("/") > 3})


def leer_ficha(url):
    """Devuelve (filas, urls_de_fotos) de una ficha. Nunca levanta: una ficha
    rota no puede tirar abajo la corrida entera."""
    try:
        h = texto(url)
        og = {k: v for k, v in re.findall(r'<meta property="og:(\w+)" content="([^"]*)"', h)}
        m = re.search(r"variants\s*=\s*(\[\{.*?\}\])\s*[;\n]", h, re.S)
        if not m:
            return [], []
        variantes = json.loads(m.group(1))
        nombre = (og.get("title") or "").strip()
        desc = (og.get("description") or nombre).strip()
        filas, fotos = [], []
        for v in variantes:
            if not v.get("is_visible", True):
                continue
            foto = https(v.get("image_url")) or https(og.get("image"))
            if not foto:
                continue
            precio = v.get("price_number")
            if not precio:
                continue
            # El grupo es el product_id pelado, igual que el catalogo que la
            # app de Tiendanube publica (verificado: retailer_id 1533904251 ->
            # retailer_product_group_id 347365089).
            #
            # NO meter option0 en la clave. En Suref option0 es la MEDIDA en 85
            # de los 97 productos, no el color: el color ya viene como
            # product_id distinto desde Tiendanube. Sufijar por option0 parte
            # cada rejilla en 40 grupos de una medida cada uno.
            grupo = str(v["product_id"])
            stock = v.get("stock")
            disponible = v.get("available", True) and (stock is None or stock > 0)
            promo = v.get("promotional_price_number")
            filas.append({
                "id": str(v["id"]),
                "item_group_id": grupo,
                "title": nombre[:195],   # sin la variante: el grupo comparte titulo
                "description": desc[:4900] or nombre,
                "availability": "in stock" if disponible else "out of stock",
                "condition": "new",
                "price": f"{float(precio):.2f} ARS",
                "sale_price": (f"{float(promo):.2f} ARS"
                               if promo and float(promo) < float(precio) else ""),
                "link": f"{url}?variant={v['id']}",
                "image_link": foto,          # se pisa mas abajo si la horneada existe
                "foto_origen": foto,
                "brand": "Suref",
                "custom_label_0": MARCO,
                "custom_label_1": v.get("sku") or "",
            })
            fotos.append(foto)
        return filas, fotos
    except Exception as e:
        print(f"  [aviso] {url}: {e}", file=sys.stderr)
        return [], []


# -------------------------------------------------------------------- hornear

def color_de_fondo(foto):
    """Promedio del borde. Evita el rectangulo visible cuando el fondo del
    producto no es blanco puro. Si el borde es oscuro, se cae a blanco: una
    foto sobre fondo negro no puede pintar el lienzo entero."""
    g = foto.convert("RGB")
    w, h = g.size
    px = ([g.getpixel((x, 0)) for x in range(0, w, max(1, w // 60))] +
          [g.getpixel((x, h - 1)) for x in range(0, w, max(1, w // 60))] +
          [g.getpixel((0, y)) for y in range(0, h, max(1, h // 60))] +
          [g.getpixel((w - 1, y)) for y in range(0, h, max(1, h // 60))])
    prom = tuple(sum(c[i] for c in px) // len(px) for i in range(3))
    return prom if sum(prom) / 3 > 140 else (255, 255, 255)


def hornear_uno(url, marco_img):
    destino = os.path.join(IMG, slug(url, MARCO) + ".jpg")
    if os.path.exists(destino):
        return destino, False
    foto = Image.open(io.BytesIO(bajar(url))).convert("RGB")
    alto = BOT - TOP
    escala = min(LIENZO / foto.width, alto / foto.height)
    nueva = foto.resize((max(1, round(foto.width * escala)), max(1, round(foto.height * escala))),
                        Image.LANCZOS)
    lienzo = Image.new("RGBA", (LIENZO, LIENZO), color_de_fondo(foto) + (255,))
    lienzo.paste(nueva, ((LIENZO - nueva.width) // 2, TOP + (alto - nueva.height) // 2))
    lienzo.alpha_composite(marco_img)
    lienzo.convert("RGB").save(destino, quality=88, optimize=True)
    return destino, True


# ----------------------------------------------------------------------- main

def main():
    limite = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    os.makedirs(IMG, exist_ok=True)
    marco_img = Image.open(os.path.join(DIR, MARCOS[MARCO])).convert("RGBA")
    if marco_img.size != (LIENZO, LIENZO):
        sys.exit(f"El marco tiene que ser {LIENZO}x{LIENZO}, es {marco_img.size}")

    urls = fichas()
    if limite:
        urls = urls[:limite]
    print(f"fichas: {len(urls)}")

    filas, fotos = [], []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for f, ft in ex.map(leer_ficha, urls):
            filas += f
            fotos += ft

    # Defensa: un error transitorio de la tienda no puede vaciar el feed.
    if not limite and len(filas) < 50:
        sys.exit(f"Solo {len(filas)} filas: la tienda no respondio bien. No se toca el feed.")

    unicas = sorted(set(fotos))
    print(f"variantes: {len(filas)} | fotos unicas: {len(unicas)}")

    nuevas = 0
    with ThreadPoolExecutor(max_workers=6) as ex:
        for _, hecha in ex.map(lambda u: hornear_uno(u, marco_img), unicas):
            nuevas += hecha
    print(f"horneadas nuevas: {nuevas}")

    disponibles = {n[:-4] for n in os.listdir(IMG) if n.endswith(".jpg")}
    json.dump(sorted(disponibles), open(os.path.join(DIR, "index.json"), "w"), indent=0)

    # El index evita huecos: si una foto todavia no se horneo, va la original.
    sin_marco = 0
    for fila in filas:
        h = slug(fila.pop("foto_origen"), MARCO)
        if h in disponibles:
            fila["image_link"] = f"{BASE_URL}/img/{h}.jpg"
        else:
            sin_marco += 1

    cols = ["id", "item_group_id", "title", "description", "availability", "condition",
            "price", "sale_price", "link", "image_link", "brand",
            "custom_label_0", "custom_label_1"]
    with open(os.path.join(DIR, "feed_brandeado.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(filas)
    print(f"feed escrito: {len(filas)} filas | sin marco todavia: {sin_marco}")


if __name__ == "__main__":
    main()

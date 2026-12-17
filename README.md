# Suref — catálogo de Meta brandeado

Imágenes del catálogo de Suref con el marco de marca horneado, y el feed que
Meta relee cada hora.

```
https://scalelabs-ar.github.io/suref-catalogo-img/feed_brandeado.csv
https://scalelabs-ar.github.io/suref-catalogo-img/img/<hash>.jpg
```

## Cómo funciona

`sync.py` lee el sitemap de `suref.com.ar` y las fichas públicas, hornea
`marco_suref_v3.png` sobre cada foto única y escribe `feed_brandeado.csv`.
La Action lo corre al :10 de cada hora; Meta lee el feed al :20.

No usa la API de Tiendanube: no tenemos token para esta tienda, así que todo
sale del sitio público. No hay credenciales en este repo.

## El marco

`marco_suref_v3.png`, 1080×1080 con el centro transparente. La fuente editable
vive en `suref/meta-overlay/fuente/` (HTML + CSS).

Dice tres cosas, las tres verificadas contra la tienda el 16/12/2026:

- **10% OFF transferencia** — la ficha de producto lo publica ($20.500 → $18.450).
- **Envíos a todo el país** — la tienda despacha al interior.
- **Fabricación propia** — ya lo usan los anuncios publicados de la cuenta.

No dice plazos de entrega a propósito. La tienda promete *despacho* al interior
en 48 hs, que es cuando sale del depósito, no cuando llega.

## Si cambiás el arte del marco, cambiá también su clave

El nombre de cada foto horneada es `sha1(url_original | clave_del_marco)[:16]`,
y la clave sale del diccionario `MARCOS` de `sync.py`, no del contenido del PNG.
Si reemplazás el archivo y dejás la clave igual, el horneado encuentra el destino
y devuelve «ya estaba»: las fotos viejas quedan con el marco viejo.

Al cambiar el arte: `"v3"` → `"v4"`, en `MARCOS` y en `MARCO`.

## Para que Meta lo lea ya, sin esperar el cron

`ads_catalog_create_product_feed_upload_session` sobre el feed, y después
verificar con `ads_catalog_list_products` pidiendo `image_url` e
`image_fetch_status`.

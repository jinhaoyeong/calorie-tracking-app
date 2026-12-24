# Training photo sources

The classifier was trained only on freely licensed Wikimedia Commons photographs.

Licenses in the cleaned set: CC BY 2.0 / 2.5 / 3.0 / 4.0, CC BY-SA 2.0 / 3.0 / 4.0, CC0,
public domain, and GFDL. Each file remains under its original Commons license. The photos
themselves are not stored in this repository.

Classes and cleaned counts:

| Class | Photos |
|---|---|
| `nasi_lemak` | 41 |
| `roti_canai` | 19 |
| `chicken_rice` | 44 |
| `char_kuey_teow` | 22 |
| `mee_goreng_mamak` | 22 |
| `nasi_goreng` | 37 |
| `laksa` | 17 |
| `satay` | 32 |
| `rendang` | 43 |
| `thosai` | 41 |
| **Total** | **318** |

Held-out test: 62 photos. Training pool: 256 photos.

The separate 80-image condition check reused these Commons files, which were not in the
training pool:

- Nasi lemak.jpg
- Roti canai.jpg
- Hainanese chicken rice.jpg
- Malaysian Char Kuey Teow.jpg
- Mee mamak.webp
- YosriNasiGoreng.jpg
- Nyonya Laksa.jpg
- Malay Satay.jpg
- Rendang dish closeup.jpg
- Dosa-malaysian.jpg

# Buku Monster Dufan: catatan proyek

Situs referensi pribadi untuk server Minecraft **Dufan Monster** (NeoForge 1.21.1). Diminta 13 Des 2026,
untuk di-hosting sendiri oleh user di Vercel pribadinya.

## Isi
- Item & resep (semua jenis, termasuk mesin mod), halaman per item: cara membuat, dipakai untuk, cara mendapatkan.
- Mob & bos: biome tempat muncul, bangunan, drop, advancement terkait.
- Struktur + biome, isi peti (loot table), enchant, advancement per mod, cara masuk dimensi.
- Tujuan: daftar bos urut saran (`site/data/goals.json`, ditulis tangan), centang tersimpan di localStorage browser.

## Struktur folder
- `site/`: yang di-deploy. HTML/CSS/JS statis, tanpa build step. `data/*.json` + `img/atlas_*.png` hasil generator.
- `tools/build_data.py`: membaca jar vanilla 1.21.1, NeoForge, dan semua jar di `%APPDATA%\.minecraft-monster\mods`,
  lalu menulis `site/data/*.json` dan atlas ikon.
- `tools/bossmap.py`: memindai file bangunan (.nbt) mod bos untuk mencari bos yang ditaruh langsung di bangunan.
  Hasilnya `tools/bossmap.json`, dipakai oleh build_data.py.

## Memperbarui data (kalau mod di server berubah)
1. Pastikan mod di `%APPDATA%\.minecraft-monster\mods` sama dengan server.
2. `python -I tools/bossmap.py` (lama, beberapa menit), lalu `python -I tools/build_data.py` (sekitar 10 detik).
3. Kalau ada bos baru, tambahkan ke `site/data/goals.json` (field `e` = entity id, `s` = id struktur dari structures.json).

## Deploy ke Vercel
- Root project = folder ini. `vercel.json` sudah mengatur `outputDirectory: site`, header `noindex`, dan cache.
- `site/robots.txt` menolak semua crawler. Tujuannya agar situs tetap pribadi (tekstur milik Mojang & pembuat mod).

## Keputusan & gotcha
- Nama item pakai bahasa Inggris (bahasa game user = en_us); teks UI bahasa Indonesia.
- Font judul: Jersey 15 (Pixelify Sans dibuang karena huruf C kapital terbaca seperti O).
- Peluang drop = perkiraan dari loot table, belum termasuk Looting/Fortune. Isi peti per struktur dicocokkan dari nama (ditandai di UI).
- Resep bersyarat mod yang tidak terpasang (Mekanism, Create, Farmer's Delight) dibuang lewat `neoforge:conditions`.
- Warna daun/rumput diberi hijau tetap untuk tekstur abu-abu (di game warnanya dari biome).
- Gambar mob tidak dibuat (model 3D ada di kode mod); ikon mob = spawn egg atau drop khasnya.
- Cara masuk Eternal Starlight belum pasti dari data: yang pasti hanya bingkai Chiseled Voidstone; halaman mengarahkan ke Portal Ruins + advancement.

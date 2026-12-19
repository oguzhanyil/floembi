"""Floem.ai: yerel dil modeliyle rapor sayfası tasarlayan ve düzenleyen asistan.

Model yalnız şemalı bir plan üretir; alan ve ölçü adları modeldeki listeyle sınırlıdır.
Planı rapor sayfasına bu paket belirlenimci olarak çevirir. Sunucu ve Desktop aynı paketi kullanır.

  catalog  model kataloğu ve bağlam seçici
  prompts  istemler, örnekler ve plan şemaları
  compose  plan → rapor sayfası, işlem listesi → sayfa değişikliği
  runtime  yönetilen llama-server süreci
  service  istekten sayfa önerisine akış
"""

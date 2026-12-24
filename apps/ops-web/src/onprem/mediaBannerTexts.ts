/**
 * Texts of the Medya tab's two media banners (owner decision of 2026-12-25, v1.0.0): the lines of en/ar/ru
 * without a lip-sync video of their own, and the videos made below the quality set in the panel. Staff-facing,
 * formal "siz". DRAFT: not signed yet; the banners stay behind ONVIZIT_MEDIA_BANNERS (off) until the owner
 * signs this wording. Spread into i18n.tsx after the older texts.
 */
export const MEDIA_BANNER_TEXT_TR = {
  "mediaBanner.lang.en": "İngilizce",
  "mediaBanner.lang.ar": "Arapça",
  "mediaBanner.lang.ru": "Rusça",
  "mediaBanner.lipsync.title": "Kendi dudak eşlemeli videosu olmayan satırlar",
  "mediaBanner.lipsync.text":
    "Bu dillerdeki bazı satırların kendi videosu yok; kiosk bu satırlarda Türkçe satırın videosunu o dilin sesiyle oynatıyor. Videoları talep edin: talep dosyası internet bağlantısı olan bir bilgisayarda üretilir, gelen medya paketini aşağıdan içe aktarırsınız.",
  "mediaBanner.lipsync.row": "{lang}: {n} satırın videosu yok, {m} satırda Türkçe video oynatılıyor",
  "mediaBanner.lipsync.button": "Videoları talep et",
  "mediaBanner.lipsync.buttonOne": "Yalnızca {lang}",
  "mediaBanner.upgrade.title": "Video kalitesini yükseltin",
  "mediaBanner.upgrade.text":
    "Bu videolar panelde seçilen kalitenin ({quality}) altında üretildi. Yeniden üretilmelerini talep edebilirsiniz; yenileri gelene kadar kiosk eski videoları oynatmaya devam eder.",
  "mediaBanner.upgrade.made": "{quality} kalitesinde",
  "mediaBanner.upgrade.unknown": "kalitesi kayıtlı değil (eski video)",
  "mediaBanner.upgrade.more": "ve {n} satır daha",
  "mediaBanner.upgrade.button": "Yeniden üretim talep et",
  "mediaBanner.requested": "Video talebi indirildi ({n} satır). İnternet bağlantısı olan bilgisayarda betikle üretin.",
};

export const MEDIA_BANNER_TEXT_EN: Record<keyof typeof MEDIA_BANNER_TEXT_TR, string> = {
  "mediaBanner.lang.en": "English",
  "mediaBanner.lang.ar": "Arabic",
  "mediaBanner.lang.ru": "Russian",
  "mediaBanner.lipsync.title": "Lines without a lip-sync video of their own",
  "mediaBanner.lipsync.text":
    "Some lines in these languages have no video of their own; for them the booth plays the Turkish line's video with that language's voice. Request the videos: the request file is rendered on a computer with an internet connection, and you import the media pack it returns below.",
  "mediaBanner.lipsync.row": "{lang}: {n} lines have no video, {m} play the Turkish video",
  "mediaBanner.lipsync.button": "Request the videos",
  "mediaBanner.lipsync.buttonOne": "{lang} only",
  "mediaBanner.upgrade.title": "Raise the video quality",
  "mediaBanner.upgrade.text":
    "These videos were made below the quality set in the panel ({quality}). You can request that they be made again; the booth keeps playing the old videos until the new ones arrive.",
  "mediaBanner.upgrade.made": "made at {quality}",
  "mediaBanner.upgrade.unknown": "quality not recorded (an older video)",
  "mediaBanner.upgrade.more": "and {n} more lines",
  "mediaBanner.upgrade.button": "Request a new render",
  "mediaBanner.requested": "The video request was downloaded ({n} lines). Render it with the script on a computer with an internet connection.",
};

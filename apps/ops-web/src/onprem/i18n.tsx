"use client";
/**
 * Texts of the on-prem admin panel pages, in Turkish (default) and English. The language is the
 * administrator's own choice, kept in this browser; it is not an account setting.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { AdminApiError } from "@/lib/adminApi";

export type Lang = "tr" | "en";
export const LANGS: ReadonlyArray<{ id: Lang; label: string }> = [
  { id: "tr", label: "Türkçe" },
  { id: "en", label: "English" },
];
const STORE_KEY = "onvizit.admin.lang";

const tr = {
  "app.name": "Önvizit",
  "app.panel": "Yönetim paneli",
  "app.skip": "İçeriğe geç",
  "app.nav": "Yönetim paneli bölümleri",
  "app.language": "Dil",
  "app.loading": "Yükleniyor",
  "app.retry": "Yeniden dene",
  "app.signOut": "Çıkış",
  "app.signingOut": "Çıkılıyor",
  "app.sessionError.title": "Oturum bilgisi alınamadı",
  "app.sessionError.text": "Sunucuya ulaşılamadı. Lütfen yeniden deneyin.",
  "app.noPage.title": "Bu hesabın açabileceği bir sayfa yok",
  "app.noPage.text": "Hesabınızın rolü bu paneldeki sayfaları kapsamıyor. Platform operatörüne başvurun.",
  "app.forbidden.title": "Bu sayfa için yetkiniz yok",
  "app.forbidden.text": "Hesabınızın rolü bu sayfayı kapsamıyor.",
  "warn.plain_http":
    "Bu panel şifrelenmemiş bağlantı (HTTP) üzerinden açık: şifreniz ve tek kullanımlık kodunuz ağ üzerinden açık olarak iletilir. Yalnızca güvenilen hastane ağında kullanın; kalıcı çözüm HTTPS'tir.",
  "warn.title": "Uyarı",

  "nav.group.manage": "Yönetim",
  "nav.settings": "Ayarlar",
  "nav.accounts": "Hesaplar",
  "nav.myAccount": "Hesabım",

  "role.platform_operator": "Platform operatörü",
  "role.content_author": "İçerik yazarı",
  "role.content_reviewer": "İçerik denetçisi",
  "role.auditor": "Denetçi",

  "signIn.title": "Giriş",
  "signIn.lead": "Kullanıcı adınız ve şifrenizle, ardından doğrulama uygulamanızdaki kodla giriş yapın. Hasta içeriği bu panelde gösterilmez.",
  "signIn.username": "Kullanıcı adı",
  "signIn.password": "Şifre",
  "signIn.continue": "Devam",
  "signIn.step": "Adım {n} / 2",
  "signIn.code.title": "Tek kullanımlık kod",
  "signIn.code.lead": "Doğrulama uygulamanızdaki 6 haneli kodu girin.",
  "signIn.code": "6 haneli kod",
  "signIn.code.hint": "Kod 30 saniyede bir değişir.",
  "signIn.submit": "Giriş yap",
  "signIn.submitting": "Giriş yapılıyor",
  "signIn.back": "Geri",
  "signIn.firstTime": "İlk girişim: tek kullanımlık şifrem var, henüz kodum yok",
  "signIn.reason.sure": "Oturumunuz sona erdi. Devam etmek için yeniden giriş yapın; kaldığınız sayfaya dönersiniz.",
  "signIn.reason.cikis": "Çıkış yaptınız.",
  "signIn.need.username": "Kullanıcı adınızı yazın.",
  "signIn.need.password": "Şifrenizi yazın.",
  "signIn.need.code": "Kod 6 rakamdan oluşur.",

  "enrol.title": "İlk giriş: şifre ve doğrulama kodu",
  "enrol.lead": "Tek kullanımlık şifreniz kabul edildi. Paneli açmak için kendi şifrenizi belirleyin ve doğrulama uygulamanızı kurun.",
  "enrol.step1": "1. Doğrulama uygulamanızla bu kare kodu okutun.",
  "enrol.qrAlt": "Doğrulama uygulaması için kare kod",
  "enrol.manual": "Kare kodu okutamıyorsanız bu anahtarı uygulamaya elle yazın:",
  "enrol.secret": "Kurulum anahtarı",
  "enrol.step2": "2. Yeni şifrenizi belirleyin.",
  "enrol.newPassword": "Yeni şifre",
  "enrol.newPassword.hint": "En az 14 karakter. Kullanıcı adınızı içermemeli.",
  "enrol.repeat": "Yeni şifre (tekrar)",
  "enrol.step3": "3. Uygulamanın gösterdiği kodu girin.",
  "enrol.submit": "Kaydet ve paneli aç",
  "enrol.need.match": "İki şifre aynı olmalı.",
  "enrol.need.length": "Şifre en az 14 karakter olmalı.",

  "err.invalid_credentials":
    "Kullanıcı adı, şifre veya kod hatalı. Art arda hatalı denemelerden sonra hesap 15 dakika kilitlenir; kilit süresince doğru bilgiler de kabul edilmez.",
  "err.too_many_attempts": "Çok fazla hatalı deneme yapıldı. Giriş {minutes} dakika süreyle durduruldu; süre dolunca yeniden deneyin.",
  "err.too_many_attempts.short": "Çok fazla hatalı deneme yapıldı. Lütfen biraz sonra yeniden deneyin.",
  "err.origin_mismatch": "İstek bu panelin adresinden gelmiyor. Paneli kurulumda verilen adresten açın.",
  "err.csrf_failed": "İstek doğrulanamadı. Sayfayı yenileyip yeniden deneyin.",
  "err.unauthorized": "Oturum açmanız gerekiyor.",
  "err.session_expired": "Oturumunuz sona erdi.",
  "err.password_change_required": "Önce şifrenizi değiştirmeniz gerekiyor.",
  "err.already_enrolled": "İlk giriş adımları tamamlanmış. Giriş sayfasından devam edin.",
  "err.first_login_not_begun": "Önce doğrulama kodu kurulmalı. Sayfayı yenileyin.",
  "err.weak_password": "Yeni şifre en az 14 karakter olmalı, kullanıcı adını içermemeli ve önceki şifreden farklı olmalı.",
  "err.reauth_failed": "Şifre veya kod hatalı. Art arda hatalı denemeler hesabı kilitler.",
  "err.code_change_not_begun": "Önce yeni doğrulama kodu kurulmalı.",
  "err.forbidden": "Bu işlem için yetkiniz yok.",
  "err.account_not_found": "Hesap bulunamadı.",
  "err.invalid_username": "Kullanıcı adı 3-64 karakter olmalı: küçük harf, rakam, nokta, tire, alt çizgi.",
  "err.invalid_role": "Geçersiz rol.",
  "err.username_taken": "Bu kullanıcı adı kullanılıyor.",
  "err.self_action_refused": "Bu işlem kendi hesabınızda yapılamaz.",
  "err.last_operator": "Son platform operatörü hesabı kapatılamaz ve rolü kaldırılamaz.",
  "err.four_eyes_same_user": "Onay, isteği yapan hesaptan farklı bir hesaptan gelmelidir.",
  "err.four_eyes_same_authenticator": "Onay farklı bir doğrulayıcı ile yapılmalıdır.",
  "err.authenticator_required": "Bu işlem için iki adımlı giriş gerekiyor.",
  "err.action_not_found": "Bekleyen işlem bulunamadı.",
  "err.action_not_pending": "İşlem artık beklemede değil.",
  "err.unknown_key": "Böyle bir ayar yok.",
  "err.out_of_bounds": "Değer bu ayarın sınırları dışında. Önceki değer korundu.",
  "err.version_conflict": "Ayarlar bu sırada başka bir oturumda değişti. Güncel değerler yüklendi; değişikliğinizi gözden geçirip yeniden kaydedin.",
  "err.version_required": "Ayarın hangi sürüm üzerinde değiştirildiği belirtilmeli. Sayfayı yenileyin.",
  "err.restart_apply_unavailable": "Bu ayar yeniden başlatma ile uygulanır; şimdilik kurulum aracından değiştirilir.",
  "err.probe_failed": "Bağlantı denemesi başarısız oldu; ayar kaydedilmedi.",
  "err.validation_error": "Gönderilen bilgi geçersiz.",
  "err.upstream_unreachable": "Sunucuya ulaşılamadı. Lütfen yeniden deneyin.",
  "err.network": "Bağlantı kurulamadı. Lütfen yeniden deneyin.",
  "err.unknown": "İşlem tamamlanamadı ({code}).",

  "settings.title": "Ayarlar",
  "settings.meta": "Çalışma zamanı ayarları · sürüm {version}",
  "settings.lead": "Buradaki değerler yeniden kurulum gerektirmeden değişir. Her ayar kendi satırından kaydedilir.",
  "settings.audit": "Her değişiklik denetim kaydına yazılır: hesabınızın kimliği, zaman, eski ve yeni değer (adreslerde yalnızca sunucu adı).",
  "settings.readOnly": "Hesabınızın rolü ayarları değiştiremez; değerleri yalnızca görüntüleyebilirsiniz.",
  "settings.groups": "Ayar grupları",
  "settings.save": "Kaydet",
  "settings.saving": "Kaydediliyor",
  "settings.saved": "{label} kaydedildi.",
  "settings.reset": "Varsayılana dön",
  "settings.default": "Varsayılan: {value}",
  "settings.bounds": "Sınır: {bounds}",
  "settings.changed": "Değiştirildi",
  "settings.atDefault": "Varsayılan",
  "settings.applies": "Uygulanma",
  "settings.applies.live": "Anında",
  "settings.applies.restart": "Yeniden başlatmada",
  "settings.appliedBy": "Uygulayan: {process}",
  "settings.notEditable": "Bu ayar yeniden başlatma ile uygulanır; şimdilik kurulum aracından değiştirilir.",
  "settings.empty": "(boş)",
  "settings.null": "Boş bırakın: ayar kapalı.",
  "settings.list.hint": "Her satıra bir öğe.",
  "settings.object.hint": "JSON nesnesi: {\"alan\": \"karşılık\"}.",
  "settings.on": "Açık",
  "settings.off": "Kapalı",
  "settings.invalid.number": "Bir sayı yazın.",
  "settings.invalid.integer": "Tam sayı yazın.",
  "settings.invalid.min": "En az {min} olmalı.",
  "settings.invalid.max": "En çok {max} olmalı.",
  "settings.invalid.minLength": "En az {min} karakter olmalı.",
  "settings.invalid.maxLength": "En çok {max} karakter olabilir.",
  "settings.invalid.pattern": "Biçim bu ayarın kuralına uymuyor.",
  "settings.invalid.minItems": "En az {min} satır olmalı.",
  "settings.invalid.maxItems": "En çok {max} satır olabilir.",
  "settings.invalid.json": "Geçerli bir JSON nesnesi yazın; değerler metin olmalı.",
  "settings.loadError": "Ayarlar yüklenemedi",

  "page.Access": "Erişim",
  "page.Database": "Veritabanı",
  "page.Settings › Model": "Model",
  "page.Settings › Speech to text": "Konuşmadan metne",
  "page.Settings › Text to speech": "Metinden konuşmaya",
  "page.Settings › Voice": "Ses",
  "page.Settings › Appointment service": "Randevu servisi",
  "page.Settings › Limits": "Sınırlar",
  "page.Settings › Features": "Özellikler",
  "page.Settings › Host and colleague": "Sunucu ve ekip arkadaşı",
  "page.Settings › Mascot and sound": "Maskot ve ses efektleri",

  "accounts.title": "Hesaplar",
  "accounts.meta": "Yönetim paneli hesapları · {count} hesap",
  "accounts.lead": "Kullanıcı adları iş takma adlarıdır (örnek: yonetici-2), kişi adı değildir. İlk hesap kurulum aracıyla açılır.",
  "accounts.readOnly": "Hesabınızın rolü hesapları değiştiremez; listeyi yalnızca görüntüleyebilirsiniz.",
  "accounts.twoPerson": "İki kişi onayı açık: hesap değişiklikleri, başka bir platform operatörü onaylayınca uygulanır.",
  "accounts.table": "Hesap listesi",
  "accounts.col.username": "Kullanıcı adı",
  "accounts.col.roles": "Roller",
  "accounts.col.status": "Durum",
  "accounts.col.lastLogin": "Son giriş",
  "accounts.col.sessions": "Açık oturum",
  "accounts.col.actions": "İşlemler",
  "accounts.you": "siz",
  "accounts.never": "Hiç",
  "accounts.status.active": "Etkin",
  "accounts.status.first_login": "İlk giriş bekleniyor",
  "accounts.status.first_login_expired": "Tek kullanımlık şifrenin süresi doldu",
  "accounts.status.locked": "Kilitli (hatalı denemeler)",
  "accounts.status.closed": "Kapalı",
  "accounts.add.title": "Hesap ekle",
  "accounts.add.username": "Kullanıcı adı",
  "accounts.add.username.hint": "3-64 karakter: küçük harf, rakam, nokta, tire, alt çizgi. Kişi adı yazmayın.",
  "accounts.add.roles": "Roller",
  "accounts.add.submit": "Hesap ekle",
  "accounts.add.need.role": "En az bir rol seçin.",
  "accounts.action.reset": "Sıfırla",
  "accounts.action.close": "Kapat",
  "accounts.action.reopen": "Aç",
  "accounts.action.endSessions": "Oturumları bitir",
  "accounts.action.roles": "Rolleri değiştir",
  "accounts.action.for": "{action}: {username}",
  "accounts.roles.title": "{username} hesabının rolleri",
  "accounts.roles.save": "Rolleri kaydet",
  "accounts.cancel": "Vazgeç",
  "accounts.confirm.reset": "{username} hesabı sıfırlansın mı? Şifresi ve doğrulama kodu silinir, açık oturumları biter; yeni bir tek kullanımlık şifre verilir.",
  "accounts.confirm.close": "{username} hesabı kapatılsın mı? Açık oturumları biter ve hesap giriş yapamaz.",
  "accounts.confirm.yes": "Evet, uygula",
  "accounts.done.closed": "{username} hesabı kapatıldı.",
  "accounts.done.reopened": "{username} hesabı açıldı; hatalı deneme kilidi de kaldırıldı.",
  "accounts.done.roles": "{username} hesabının rolleri güncellendi.",
  "accounts.done.sessions": "{username} hesabının {count} oturumu bitirildi.",
  "accounts.done.pending": "İstek kaydedildi. Başka bir platform operatörü 60 dakika içinde onaylayınca uygulanır.",
  "accounts.otp.title": "{username} için tek kullanımlık şifre",
  "accounts.otp.text": "Bu şifre yalnızca şimdi gösterilir ve {until} tarihine kadar geçerlidir. Hesap sahibine elden verin; ilk girişte kendi şifresini ve doğrulama kodunu belirleyecek.",
  "accounts.otp.label": "Tek kullanımlık şifre",
  "accounts.otp.dismiss": "Şifreyi teslim ettim, kapat",
  "accounts.pending.title": "Onay bekleyen değişiklikler",
  "accounts.pending.approve": "Onayla",
  "accounts.pending.reject": "Reddet",
  "accounts.pending.withdraw": "Geri çek",
  "accounts.pending.yours": "Sizin isteğiniz: başka bir hesap onaylamalı.",
  "accounts.pending.expires": "Son onay: {until}",
  "accounts.kind.account.create": "Hesap ekle: {target}",
  "accounts.kind.account.reset": "Hesabı sıfırla: {target}",
  "accounts.kind.account.lock": "Hesabı kapat: {target}",
  "accounts.kind.account.unlock": "Hesabı aç: {target}",
  "accounts.kind.account.roles": "Rolleri değiştir: {target}",
  "accounts.loadError": "Hesaplar yüklenemedi",
  "accounts.recover": "Kilitlenen son operatör hesabı pod üzerinde kurulum aracıyla açılır: onvizit-admin reset-admin.",

  "me.title": "Hesabım",
  "me.meta": "{username} · {roles}",
  "me.session.title": "Bu oturum",
  "me.session.idle": "İşlem yapılmazsa {minutes} dakika sonra kapanır.",
  "me.session.until": "Her durumda {until} saatinde kapanır.",
  "me.session.endOthers": "Diğer oturumlarımı bitir",
  "me.session.ended": "Diğer oturumlarınız bitirildi ({count}).",
  "me.password.title": "Şifre değiştir",
  "me.current": "Geçerli şifre",
  "me.code": "Doğrulama uygulamasındaki kod",
  "me.password.submit": "Şifreyi değiştir",
  "me.password.done": "Şifreniz değişti. Diğer oturumlarınız kapatıldı.",
  "me.code.title": "Doğrulama uygulamasını değiştir",
  "me.code.lead": "Kodu başka bir telefona ya da uygulamaya taşımak için. Eski kod, yenisi doğrulanana kadar geçerli kalır. Uygulamayı kaybettiyseniz bir platform operatörü hesabınızı sıfırlar.",
  "me.code.begin": "Yeni kurulum anahtarı üret",
  "me.code.new": "Yeni uygulamanın gösterdiği kod",
  "me.code.complete": "Yeni kodu doğrula",
  "me.code.done": "Doğrulama uygulaması değişti. Diğer oturumlarınız kapatıldı.",
} as const;

export type MessageKey = keyof typeof tr;

const en: Record<MessageKey, string> = {
  "app.name": "Önvizit",
  "app.panel": "Admin panel",
  "app.skip": "Skip to content",
  "app.nav": "Admin panel sections",
  "app.language": "Language",
  "app.loading": "Loading",
  "app.retry": "Try again",
  "app.signOut": "Sign out",
  "app.signingOut": "Signing out",
  "app.sessionError.title": "Could not read the session",
  "app.sessionError.text": "The server could not be reached. Please try again.",
  "app.noPage.title": "This account has no page to open",
  "app.noPage.text": "The role of your account covers none of the pages of this panel. Ask a platform operator.",
  "app.forbidden.title": "You may not open this page",
  "app.forbidden.text": "The role of your account does not cover this page.",
  "warn.plain_http":
    "This panel is open over an unencrypted connection (HTTP): your password and one-time code cross the network in the clear. Use it only on the trusted hospital network; the lasting fix is HTTPS.",
  "warn.title": "Warning",

  "nav.group.manage": "Administration",
  "nav.settings": "Settings",
  "nav.accounts": "Accounts",
  "nav.myAccount": "My account",

  "role.platform_operator": "Platform operator",
  "role.content_author": "Content author",
  "role.content_reviewer": "Content reviewer",
  "role.auditor": "Auditor",

  "signIn.title": "Sign in",
  "signIn.lead": "Sign in with your username and password, then the code from your authenticator app. No patient content is shown in this panel.",
  "signIn.username": "Username",
  "signIn.password": "Password",
  "signIn.continue": "Continue",
  "signIn.step": "Step {n} of 2",
  "signIn.code.title": "One-time code",
  "signIn.code.lead": "Enter the 6-digit code from your authenticator app.",
  "signIn.code": "6-digit code",
  "signIn.code.hint": "The code changes every 30 seconds.",
  "signIn.submit": "Sign in",
  "signIn.submitting": "Signing in",
  "signIn.back": "Back",
  "signIn.firstTime": "First sign-in: I have a one-time password and no code yet",
  "signIn.reason.sure": "Your session has ended. Sign in again to continue; you will return to the page you were on.",
  "signIn.reason.cikis": "You have signed out.",
  "signIn.need.username": "Enter your username.",
  "signIn.need.password": "Enter your password.",
  "signIn.need.code": "The code has 6 digits.",

  "enrol.title": "First sign-in: password and one-time code",
  "enrol.lead": "Your one-time password was accepted. To open the panel, choose your own password and set up your authenticator app.",
  "enrol.step1": "1. Scan this QR code with your authenticator app.",
  "enrol.qrAlt": "QR code for the authenticator app",
  "enrol.manual": "If you cannot scan the code, type this key into the app:",
  "enrol.secret": "Setup key",
  "enrol.step2": "2. Choose your new password.",
  "enrol.newPassword": "New password",
  "enrol.newPassword.hint": "At least 14 characters. It must not contain your username.",
  "enrol.repeat": "New password (again)",
  "enrol.step3": "3. Enter the code the app shows.",
  "enrol.submit": "Save and open the panel",
  "enrol.need.match": "The two passwords must match.",
  "enrol.need.length": "The password needs at least 14 characters.",

  "err.invalid_credentials":
    "Wrong username, password or code. After repeated wrong attempts the account is locked for 15 minutes; while it is locked, correct details are refused as well.",
  "err.too_many_attempts": "Too many wrong attempts. Sign-in is held back for {minutes} minutes; try again after that.",
  "err.too_many_attempts.short": "Too many wrong attempts. Please try again in a while.",
  "err.origin_mismatch": "The request does not come from this panel's address. Open the panel from the address given at installation.",
  "err.csrf_failed": "The request could not be verified. Reload the page and try again.",
  "err.unauthorized": "You need to sign in.",
  "err.session_expired": "Your session has ended.",
  "err.password_change_required": "You need to change your password first.",
  "err.already_enrolled": "The first sign-in steps are complete. Continue from the sign-in page.",
  "err.first_login_not_begun": "The one-time code has to be set up first. Reload the page.",
  "err.weak_password": "The new password needs at least 14 characters, must not contain the username and must differ from the previous one.",
  "err.reauth_failed": "Wrong password or code. Repeated wrong attempts lock the account.",
  "err.code_change_not_begun": "The new one-time code has to be set up first.",
  "err.forbidden": "You may not do this.",
  "err.account_not_found": "Account not found.",
  "err.invalid_username": "A username has 3 to 64 characters: lower-case letters, digits, dot, dash, underscore.",
  "err.invalid_role": "Invalid role.",
  "err.username_taken": "This username is in use.",
  "err.self_action_refused": "You cannot do this to your own account.",
  "err.last_operator": "The last platform operator account cannot be closed or lose the role.",
  "err.four_eyes_same_user": "The approval has to come from an account other than the one that asked.",
  "err.four_eyes_same_authenticator": "The approval has to be made with a different authenticator.",
  "err.authenticator_required": "This needs a two-step sign-in.",
  "err.action_not_found": "Pending change not found.",
  "err.action_not_pending": "The change is no longer pending.",
  "err.unknown_key": "There is no such setting.",
  "err.out_of_bounds": "The value is outside this setting's bounds. The previous value was kept.",
  "err.version_conflict": "The settings were changed in another session meanwhile. The current values were loaded; check your change and save again.",
  "err.version_required": "The version the change was made on is missing. Reload the page.",
  "err.restart_apply_unavailable": "This setting is applied by a restart; for now it is changed with the installer tool.",
  "err.probe_failed": "The connection check failed; the setting was not saved.",
  "err.validation_error": "The submitted data is not valid.",
  "err.upstream_unreachable": "The server could not be reached. Please try again.",
  "err.network": "No connection. Please try again.",
  "err.unknown": "The action could not be completed ({code}).",

  "settings.title": "Settings",
  "settings.meta": "Runtime settings · version {version}",
  "settings.lead": "These values change without a reinstall. Each setting is saved from its own row.",
  "settings.audit": "Every change is written to the audit log: your account id, the time, the old and the new value (for an address, the host only).",
  "settings.readOnly": "The role of your account cannot change settings; you can only view the values.",
  "settings.groups": "Setting groups",
  "settings.save": "Save",
  "settings.saving": "Saving",
  "settings.saved": "{label} saved.",
  "settings.reset": "Back to default",
  "settings.default": "Default: {value}",
  "settings.bounds": "Bounds: {bounds}",
  "settings.changed": "Changed",
  "settings.atDefault": "Default",
  "settings.applies": "Applies",
  "settings.applies.live": "Live",
  "settings.applies.restart": "On restart",
  "settings.appliedBy": "Applied by: {process}",
  "settings.notEditable": "This setting is applied by a restart; for now it is changed with the installer tool.",
  "settings.empty": "(empty)",
  "settings.null": "Leave empty: the setting is off.",
  "settings.list.hint": "One item per line.",
  "settings.object.hint": "A JSON object: {\"field\": \"mapped name\"}.",
  "settings.on": "On",
  "settings.off": "Off",
  "settings.invalid.number": "Enter a number.",
  "settings.invalid.integer": "Enter a whole number.",
  "settings.invalid.min": "At least {min}.",
  "settings.invalid.max": "At most {max}.",
  "settings.invalid.minLength": "At least {min} characters.",
  "settings.invalid.maxLength": "At most {max} characters.",
  "settings.invalid.pattern": "The format does not fit this setting's rule.",
  "settings.invalid.minItems": "At least {min} lines.",
  "settings.invalid.maxItems": "At most {max} lines.",
  "settings.invalid.json": "Enter a valid JSON object; values must be text.",
  "settings.loadError": "The settings could not be loaded",

  "page.Access": "Access",
  "page.Database": "Database",
  "page.Settings › Model": "Model",
  "page.Settings › Speech to text": "Speech to text",
  "page.Settings › Text to speech": "Text to speech",
  "page.Settings › Voice": "Voice",
  "page.Settings › Appointment service": "Appointment service",
  "page.Settings › Limits": "Limits",
  "page.Settings › Features": "Features",
  "page.Settings › Host and colleague": "Host and colleague",
  "page.Settings › Mascot and sound": "Mascot and sound",

  "accounts.title": "Accounts",
  "accounts.meta": "Admin panel accounts · {count} accounts",
  "accounts.lead": "Usernames are work aliases (for example yonetici-2), never a person's name. The first account is made with the installer tool.",
  "accounts.readOnly": "The role of your account cannot change accounts; you can only view the list.",
  "accounts.twoPerson": "Two-person approval is on: an account change is applied once another platform operator approves it.",
  "accounts.table": "Account list",
  "accounts.col.username": "Username",
  "accounts.col.roles": "Roles",
  "accounts.col.status": "Status",
  "accounts.col.lastLogin": "Last sign-in",
  "accounts.col.sessions": "Open sessions",
  "accounts.col.actions": "Actions",
  "accounts.you": "you",
  "accounts.never": "Never",
  "accounts.status.active": "Active",
  "accounts.status.first_login": "Waiting for first sign-in",
  "accounts.status.first_login_expired": "One-time password expired",
  "accounts.status.locked": "Locked (wrong attempts)",
  "accounts.status.closed": "Closed",
  "accounts.add.title": "Add an account",
  "accounts.add.username": "Username",
  "accounts.add.username.hint": "3 to 64 characters: lower-case letters, digits, dot, dash, underscore. Do not use a person's name.",
  "accounts.add.roles": "Roles",
  "accounts.add.submit": "Add account",
  "accounts.add.need.role": "Choose at least one role.",
  "accounts.action.reset": "Reset",
  "accounts.action.close": "Close",
  "accounts.action.reopen": "Reopen",
  "accounts.action.endSessions": "End sessions",
  "accounts.action.roles": "Change roles",
  "accounts.action.for": "{action}: {username}",
  "accounts.roles.title": "Roles of {username}",
  "accounts.roles.save": "Save roles",
  "accounts.cancel": "Cancel",
  "accounts.confirm.reset": "Reset {username}? Its password and one-time code are removed and its open sessions end; a new one-time password is issued.",
  "accounts.confirm.close": "Close {username}? Its open sessions end and it cannot sign in.",
  "accounts.confirm.yes": "Yes, apply",
  "accounts.done.closed": "{username} was closed.",
  "accounts.done.reopened": "{username} was reopened; a lock from wrong attempts was cleared as well.",
  "accounts.done.roles": "The roles of {username} were updated.",
  "accounts.done.sessions": "{count} sessions of {username} were ended.",
  "accounts.done.pending": "The request was recorded. It is applied once another platform operator approves it within 60 minutes.",
  "accounts.otp.title": "One-time password for {username}",
  "accounts.otp.text": "This password is shown only now and is valid until {until}. Hand it to the account holder in person; at first sign-in they choose their own password and set up their one-time code.",
  "accounts.otp.label": "One-time password",
  "accounts.otp.dismiss": "I have handed it over, close",
  "accounts.pending.title": "Changes waiting for approval",
  "accounts.pending.approve": "Approve",
  "accounts.pending.reject": "Reject",
  "accounts.pending.withdraw": "Withdraw",
  "accounts.pending.yours": "Your request: another account has to approve it.",
  "accounts.pending.expires": "Approve by: {until}",
  "accounts.kind.account.create": "Add account: {target}",
  "accounts.kind.account.reset": "Reset account: {target}",
  "accounts.kind.account.lock": "Close account: {target}",
  "accounts.kind.account.unlock": "Reopen account: {target}",
  "accounts.kind.account.roles": "Change roles: {target}",
  "accounts.loadError": "The accounts could not be loaded",
  "accounts.recover": "A locked last operator account is reopened on the pod with the installer tool: onvizit-admin reset-admin.",

  "me.title": "My account",
  "me.meta": "{username} · {roles}",
  "me.session.title": "This session",
  "me.session.idle": "It closes after {minutes} minutes without activity.",
  "me.session.until": "It closes at {until} in any case.",
  "me.session.endOthers": "End my other sessions",
  "me.session.ended": "Your other sessions were ended ({count}).",
  "me.password.title": "Change password",
  "me.current": "Current password",
  "me.code": "Code from the authenticator app",
  "me.password.submit": "Change password",
  "me.password.done": "Your password was changed. Your other sessions were closed.",
  "me.code.title": "Change the authenticator app",
  "me.code.lead": "To move the code to another phone or app. The old code stays valid until the new one is confirmed. If you lost the app, a platform operator resets your account.",
  "me.code.begin": "Create a new setup key",
  "me.code.new": "Code shown by the new app",
  "me.code.complete": "Confirm the new code",
  "me.code.done": "The authenticator app was changed. Your other sessions were closed.",
};

export const MESSAGES: Record<Lang, Record<MessageKey, string>> = { tr, en };

export type Translate = (key: MessageKey, vars?: Record<string, string | number>) => string;

export function translate(lang: Lang, key: MessageKey, vars: Record<string, string | number> = {}): string {
  return MESSAGES[lang][key].replace(/\{(\w+)\}/g, (whole, name: string) => (name in vars ? String(vars[name]) : whole));
}

/** A key that may or may not be in the catalogue (registry page names, roles from the API). */
export function translateOr(lang: Lang, key: string, fallback: string, vars?: Record<string, string | number>): string {
  return key in MESSAGES[lang] ? translate(lang, key as MessageKey, vars) : fallback;
}

/** The sentence for a failed API call, from its closed error code. */
export function errorText(t: Translate, lang: Lang, error: unknown): string {
  const e = error as Partial<AdminApiError> | null;
  const code = typeof e?.code === "string" ? e.code : "unknown";
  if (code === "too_many_attempts") {
    return e?.retryAfterS ? t("err.too_many_attempts", { minutes: Math.max(1, Math.ceil(e.retryAfterS / 60)) }) : t("err.too_many_attempts.short");
  }
  const key = `err.${code}`;
  if (key in MESSAGES[lang]) return t(key as MessageKey);
  // A code this build does not know: the API's own Turkish sentence, or the code itself.
  if (lang === "tr" && e?.serverMessage) return e.serverMessage;
  return t("err.unknown", { code });
}

type I18n = { lang: Lang; setLang: (lang: Lang) => void; t: Translate };
const I18nContext = createContext<I18n>({ lang: "tr", setLang: () => undefined, t: (key, vars) => translate("tr", key, vars) });

function storedLang(): Lang {
  if (typeof window === "undefined") return "tr";
  try {
    return window.localStorage.getItem(STORE_KEY) === "en" ? "en" : "tr";
  } catch {
    return "tr";
  }
}

export function I18nProvider({ children, initial }: { children: ReactNode; initial?: Lang }) {
  // The provider is mounted in the browser only, after the sign-in mode is known, so reading the
  // stored choice here cannot disagree with a server-rendered page.
  const [lang, setLangState] = useState<Lang>(() => initial ?? storedLang());
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);
  const setLang = useCallback((next: Lang) => {
    setLangState(next);
    try {
      window.localStorage.setItem(STORE_KEY, next);
    } catch {
      // A browser that refuses storage keeps the choice for this page only.
    }
  }, []);
  const value = useMemo<I18n>(() => ({ lang, setLang, t: (key, vars) => translate(lang, key, vars) }), [lang, setLang]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export const useI18n = () => useContext(I18nContext);

/** The language choice, as two buttons with the language's own name. */
export function LanguageSwitch() {
  const { lang, setLang, t } = useI18n();
  return (
    <div className="onp-lang" role="group" aria-label={t("app.language")}>
      {LANGS.map((l) => (
        <button key={l.id} type="button" lang={l.id} className={l.id === lang ? "onp-lang__btn is-on" : "onp-lang__btn"} aria-pressed={l.id === lang} onClick={() => setLang(l.id)}>
          {l.label}
        </button>
      ))}
    </div>
  );
}

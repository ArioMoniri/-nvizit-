# Admin panel: signing in, accounts and recovery (on-prem)

For the person who runs the pod. There are two panels: the booth and the admin panel. The admin panel signs in
against accounts kept on the pod itself (a password and a six-digit code from an authenticator app). The
installer prints the panel's address at the end of setup, for example `https://<pod-ip>:8444`.

Usernames are work aliases such as `yonetici-1`: lower-case letters, digits, dot, dash and underscore, 3 to 64
characters. Never use a person's name. Commands below are run on the pod, in a terminal that is not being
recorded, because a one-time password is printed once.

## 1. First sign-in (once, after installation)

1. On the pod, create the first account:

   ```sh
   onvizit-admin create-first-admin --username yonetici-1
   ```

   It prints a one-time password, valid for 72 hours, and refuses to run once any account exists. There is no
   default account and no web form that creates the first one.
2. Open the admin panel address in a browser. With the default HTTPS setup, trust the pod's certificate once.
3. Enter the username and the one-time password and choose **Devam** (Continue).
4. On the code step choose **İlk girişim: tek kullanımlık şifrem var, henüz kodum yok** (first sign-in, no code
   yet).
5. The panel shows a QR code. Scan it with an authenticator app on your phone (any app that supports
   time-based codes). If you cannot scan it, type the setup key shown under the code into the app.
6. Choose your own password (14 characters or more, not containing the username), repeat it, enter the code
   the app now shows and choose **Kaydet ve paneli aç**.

The one-time password stops working at that moment. If you leave before step 6, nothing has changed: start
again with the same one-time password.

Keep the pod's clock right. A code is accepted 30 seconds early or late; a clock that is further off makes
every code wrong.

## 2. Every later sign-in

Username and password, **Devam**, then the six-digit code from the app, **Giriş yap**. The panel closes the
session after 30 minutes without activity and after 8 hours in any case, and returns to the page you were on
after you sign in again.

A wrong username, password or code always gets the same message. After five wrong attempts from one computer
for one username, sign-in from there is held back for 15 minutes and the page says so. After ten wrong
attempts in a row the account is locked for 15 minutes; during that time correct details are refused too.

The language (Türkçe / English) is chosen at the top of the sign-in page and of every page.

## 3. Adding another admin

In the panel: **Hesaplar** (Accounts) › **Hesap ekle**. Enter a username, choose the roles and confirm. The
panel shows a one-time password once; hand it over in person. The new admin then follows section 1 from
step 2.

| Role | Can |
| --- | --- |
| Platform operatörü (`platform_operator`) | Everything: settings, accounts, records |
| Denetçi (`auditor`) | Read settings and the account list |
| Kayıt görüntüleyici (`records_viewer`) | Read settings; open the pre-visit rows under **Kayıtlar** (section 8) |
| İçerik yazarı, İçerik denetçisi | Read settings; content pages as they are added |

The same from the pod, when nobody can sign in:

```sh
onvizit-admin create-admin --username denetci-1 --role auditor
```

Create a second `platform_operator` account early and keep its one-time password sealed, or enrol it. A
single operator who loses the phone needs the pod's command line (section 5).

## 4. Day-to-day account work (panel, Hesaplar)

| Need | Action |
| --- | --- |
| Someone forgot the password or lost the authenticator app | **Sıfırla** on the account: a new one-time password, the old password and code are removed, open sessions end |
| Someone left | **Kapat**: the account cannot sign in and its sessions end. **Aç** reopens it |
| An account is locked after wrong attempts | Wait 15 minutes, or **Aç** on the account |
| A computer was left signed in | **Oturumları bitir** on the account; for your own account every other session ends |
| Change what someone may do | **Rolleri değiştir** |

Your own account, under **Hesabım**: change your password (needs the current password and a code), move the
code to another phone (the old code works until the new one is confirmed), end your other sessions.

You cannot close your own account or change your own roles, and the last platform operator account cannot be
closed or lose the role.

## 5. Recovering when nobody can sign in

On the pod:

```sh
onvizit-admin reset-admin --username yonetici-1
```

It prints a new one-time password, removes the old password and the code secret, ends every session of the
account and clears a lock. Then sign in as in section 1 from step 2. If the username is not known any more,
create a new operator instead: `onvizit-admin create-admin --username yonetici-2`.

Each command and each change in the panel writes one row to the admin audit log with the account's id; no
username, password or code is written to a log.

## 6. Plain HTTP

If the pod was installed with `--scheme http`, the panel works by address and port without a certificate,
and shows a standing warning on every page: the password and the code cross the network unencrypted. Use it
only on the trusted hospital network. The session cookie cannot be marked `Secure` in this mode; everything
else (HttpOnly, SameSite=Strict, the origin and CSRF checks, the lock and the hold) is the same. The lasting
fix is HTTPS.

## 7. Two-person approval (optional, off by default)

With `ONVIZIT_TWO_PERSON_APPROVAL=true`, adding, resetting, closing, reopening an account and changing roles
are recorded as a request, and a different platform operator approves it under **Hesaplar** within
60 minutes; the one-time password is then shown to the approver. Create the second operator account before
switching it on. Ending sessions is never held back.

## 8. Checking what was written to the database (Kayıtlar)

**Kayıtlar** (Records) lists the pre-visit rows the booth wrote, newest visit first, for platform operators
and records viewers. Filter by visit date, department, red (yes/no) and status; the filters are part of the
page address, so the browser's back button keeps them. Each row shows its number, visit date, department,
status, red, revision, last change, whether the patient approved the story and whether ICD suggestions are
present. The patient appears only as the last two digits of the TC number and the initials.

Open a row to see its latest revision: **Form JSON** (the stored form, formatted), **Sayfa** (the stored page,
in a frame with scripts and outside links off; the page's own style block is not applied there),
**Hikâye** (the patient story and when it was approved), **ICD** (the suggestion block, if the row has
one) and **Revizyonlar** (every revision with its time and the parts it changed). The summary names the rules
that set red, and which required parts of the form are missing, if any.

**Tam kimliği göster** shows the full TC number and name of that one row. It is limited to ten times in ten
minutes per account. The page only reads: nothing can be changed, removed, exported or downloaded here, and
every list, opened row and identity shown is written to the admin audit log with the account's id and the
row number, never the content. To give someone this view and nothing else, add an account with the role
**Kayıt görüntüleyici** only.

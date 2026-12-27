Name:           pureline
Version:        0.1.0
Release:        5%{?dist}
Summary:        Filters pictures on websites
# Not published; the licence is the owner's to choose.
License:        LicenseRef-Proprietary
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  python3-devel
BuildRequires:  desktop-file-utils
Requires:       python3
Requires:       python3-gobject
Requires:       gobject-introspection
Requires:       gtk4
Requires:       libadwaita >= 1.6
Requires:       libsecret
Requires:       NetworkManager >= 1.42
Requires:       openssl
Requires:       polkit
Requires:       ca-certificates
Requires:       hicolor-icon-theme
Requires:       systemd

%description
Joins this computer to a Pureline account with a one-time code and connects it to
the filtering server through NetworkManager. Pictures are checked on the server.

%prep
%autosetup

%build

%install
install -d %{buildroot}%{_datadir}/%{name}
cp -a pureline %{buildroot}%{_datadir}/%{name}/
install -Dpm755 data/pureline %{buildroot}%{_bindir}/pureline
install -Dpm755 data/pureline-certificate %{buildroot}%{_libexecdir}/pureline-certificate
install -Dpm644 data/pureline-guard.service -t %{buildroot}%{_unitdir}
install -Dpm755 data/pureline-guard-generator -t %{buildroot}%{_systemdgeneratordir}
install -Dpm644 data/com.davidpovarsky.pureline.policy -t %{buildroot}%{_datadir}/polkit-1/actions
install -Dpm644 data/com.davidpovarsky.Pureline.svg -t %{buildroot}%{_datadir}/icons/hicolor/scalable/apps
desktop-file-install --dir=%{buildroot}%{_datadir}/applications data/com.davidpovarsky.Pureline.desktop
%py_byte_compile %{python3} %{buildroot}%{_datadir}/%{name}

%post
systemctl daemon-reload
if [ -e /var/lib/pureline/lock ] || [ -e /var/lib/pureline/lock.bak ]; then
    # A manual restart is refused while locked. Restart=always loads the upgraded code.
    systemctl kill --kill-whom=main --signal=TERM pureline-guard.service || systemctl start pureline-guard.service
else
    systemctl enable pureline-guard.service
    systemctl restart pureline-guard.service
fi

%preun
# Uninstalling must not leave a tunnel or a trusted certificate that no app can remove any more.
if [ $1 -eq 0 ]; then
    refuse() {
        echo 'צריך לפתוח את הנעילה לפני הסרת Pureline.' >&2
        echo 'Unlock Pureline before uninstalling it.' >&2
        exit 1
    }
    test ! -e /var/lib/pureline/lock && test ! -e /var/lib/pureline/lock.bak || refuse
    systemctl stop pureline-guard.service || exit 1
    # A lock could have been saved between the check and the stop.
    if [ -e /var/lib/pureline/lock ] || [ -e /var/lib/pureline/lock.bak ]; then
        systemctl start pureline-guard.service
        refuse
    fi
    systemctl disable pureline-guard.service
    rm -f /var/lib/pureline/lock.new /var/lib/pureline/removed /var/lib/pureline/removed.new
    rmdir /var/lib/pureline 2>/dev/null || :
    nmcli connection delete uuid 5a1f6f0e-3c0b-4b8e-9d0e-707572656c69 >/dev/null 2>&1 || :
    %{_libexecdir}/pureline-certificate remove >/dev/null 2>&1 || :
fi

%postun
if [ $1 -eq 0 ]; then
    systemctl daemon-reload
fi

%files
%{_unitdir}/pureline-guard.service
%{_systemdgeneratordir}/pureline-guard-generator
%{_bindir}/pureline
%{_libexecdir}/pureline-certificate
%{_datadir}/%{name}
%{_datadir}/polkit-1/actions/com.davidpovarsky.pureline.policy
%{_datadir}/icons/hicolor/scalable/apps/com.davidpovarsky.Pureline.svg
%{_datadir}/applications/com.davidpovarsky.Pureline.desktop

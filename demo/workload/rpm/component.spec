Name: %{component_name}
Version: %{component_version}
Release: 1
Summary: Cargo Vroom shipment extension data
License: MIT
BuildArch: noarch
Source0: %{component_file}

%description
Optional extension data for a distribution consumer.

%install
install -D -m 0644 %{SOURCE0} %{buildroot}%{_datadir}/vroom-demo/components/%{component_file}

%files
%{_datadir}/vroom-demo/components/%{component_file}

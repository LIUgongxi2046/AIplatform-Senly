CREATE ROLE senly_desktop LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
GRANT USAGE ON SCHEMA desktop TO senly_desktop;
GRANT SELECT, INSERT, UPDATE ON desktop.desktop_session, desktop.assistant_settings,
    desktop.client_release, desktop.command TO senly_desktop;
GRANT USAGE ON SCHEMA governance TO senly_desktop;
GRANT SELECT, INSERT ON governance.audit_event TO senly_desktop;
GRANT SELECT, INSERT, UPDATE ON governance.audit_sequence TO senly_desktop;

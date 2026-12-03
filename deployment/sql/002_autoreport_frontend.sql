-- Frontend setup for the AutoReport recipient editor.
-- Prerequisite: 001_autoreport_core.sql has completed successfully.
-- Run once on PROD after confirming the reserved IDs below are unused.

USE ReportDB;
GO

IF DB_ID(N'IdentityServer') IS NULL OR DB_ID(N'Translation') IS NULL
    THROW 50100, 'IdentityServer and Translation databases must be available on this SQL Server instance.', 1;
IF OBJECT_ID(N'dbo.T_CONTROL_Report', N'U') IS NULL
   OR OBJECT_ID(N'dbo.T_CONTROL_Report_DataSource', N'U') IS NULL
   OR OBJECT_ID(N'dbo.T_CONTROL_Report_DataSourceColumns', N'U') IS NULL
   OR OBJECT_ID(N'dbo.T_CONTROL_Layout_Tiles', N'U') IS NULL
   OR OBJECT_ID(N'dbo.T_CONTROL_Layout_Table', N'U') IS NULL
   OR OBJECT_ID(N'dbo.T_CONTROL_Layout_Text', N'U') IS NULL
   OR OBJECT_ID(N'dbo.T_CONTROL_Layout_TileOption', N'U') IS NULL
   OR OBJECT_ID(N'dbo.T_CONTROL_Report_DataSourceColumnsValidation', N'U') IS NULL
   OR OBJECT_ID(N'dbo.T_CONTROL_Report_DataSourceColumnsFormatting', N'U') IS NULL
    THROW 50101, 'ReportDB frontend configuration tables are missing.', 1;
IF NOT EXISTS (
       SELECT 1 FROM IdentityServer.sys.tables t
       JOIN IdentityServer.sys.schemas s ON s.schema_id = t.schema_id
       WHERE s.name = N'dbo' AND t.name = N'T_CONTROL_GenericHeaderBar'
   )
   OR NOT EXISTS (
       SELECT 1 FROM IdentityServer.sys.tables t
       JOIN IdentityServer.sys.schemas s ON s.schema_id = t.schema_id
       WHERE s.name = N'dbo' AND t.name = N'T_CONTROL_HeaderBarFunctionality'
   )
   OR NOT EXISTS (
       SELECT 1 FROM IdentityServer.sys.tables t
       JOIN IdentityServer.sys.schemas s ON s.schema_id = t.schema_id
       WHERE s.name = N'dbo' AND t.name = N'MenuItem'
   )
   OR NOT EXISTS (
       SELECT 1 FROM Translation.sys.tables t
       JOIN Translation.sys.schemas s ON s.schema_id = t.schema_id
       WHERE s.name = N'dbo' AND t.name = N'Translation'
   )
    THROW 50102, 'IdentityServer or Translation prerequisite tables are missing.', 1;

IF EXISTS (SELECT 1 FROM IdentityServer.dbo.T_CONTROL_GenericHeaderBar WHERE HeaderBarID = 950)
   OR EXISTS (SELECT 1 FROM IdentityServer.dbo.T_CONTROL_HeaderBarFunctionality WHERE HeaderBarFunctionalityID = 95001)
   OR EXISTS (SELECT 1 FROM IdentityServer.dbo.MenuItem WHERE MenuItemID = 950)
   OR EXISTS (SELECT 1 FROM dbo.T_CONTROL_Report WHERE ReportID = 950)
   OR EXISTS (SELECT 1 FROM dbo.T_CONTROL_Report_DataSource WHERE ReportDataSourceID IN (9501,9502))
   OR EXISTS (SELECT 1 FROM dbo.T_CONTROL_Report_DataSourceColumns WHERE ReportDataSourceColumnsID BETWEEN 950100 AND 950204)
   OR EXISTS (SELECT 1 FROM dbo.T_CONTROL_Layout_Tiles WHERE TileID IN (9501,9502,9503))
   OR EXISTS (SELECT 1 FROM dbo.T_CONTROL_Layout_Table WHERE TableID = 9501)
   OR EXISTS (SELECT 1 FROM dbo.T_CONTROL_Layout_Text WHERE TextId IN (9501,9503))
   OR EXISTS (SELECT 1 FROM dbo.T_CONTROL_Layout_TileOption WHERE TileID IN (9501,9502,9503))
    THROW 50103, 'One or more reserved AutoReport frontend IDs are already in use; reconcile before deployment.', 1;

SET XACT_ABORT ON;
BEGIN TRANSACTION;

SET IDENTITY_INSERT IdentityServer.dbo.T_CONTROL_GenericHeaderBar ON;
INSERT INTO IdentityServer.dbo.T_CONTROL_GenericHeaderBar
    (HeaderBarID, Report, PageURLEnding, HeaderTranslationKey, TimestampConfigurationID, ScenID)
VALUES (950, N'AutoReportRecipients_Main', N'GenericReport',
        N'TN_AutoReportRecipients_Main_Titel', NULL, NULL);
SET IDENTITY_INSERT IdentityServer.dbo.T_CONTROL_GenericHeaderBar OFF;

SET IDENTITY_INSERT IdentityServer.dbo.T_CONTROL_HeaderBarFunctionality ON;
INSERT INTO IdentityServer.dbo.T_CONTROL_HeaderBarFunctionality
    (HeaderBarFunctionalityID, HeaderBarID, Functionality, Level, [Order])
VALUES (95001, 950, N'Logout', 0, 1);
SET IDENTITY_INSERT IdentityServer.dbo.T_CONTROL_HeaderBarFunctionality OFF;

SET IDENTITY_INSERT IdentityServer.dbo.MenuItem ON;
INSERT INTO IdentityServer.dbo.MenuItem
    (MenuItemID, MenuItemName, TranslationKey, URL, Permission, IsGeneric,
     Display, DisplayOrder, HeaderBarID, MenuCategoryID, ConfidentialityId)
VALUES (950, N'AutoReportRecipients_Main', N'TN_AutoReportRecipients_Main_Titel',
        N'/data-quality/genericreport', N'AutoReportRecipientsClaim', 1,
        1, 2, 950, 24, 3);
SET IDENTITY_INSERT IdentityServer.dbo.MenuItem OFF;

SET IDENTITY_INSERT dbo.T_CONTROL_Report ON;
INSERT INTO dbo.T_CONTROL_Report
    (ReportID, ReportName, MenuItemID, MeasurementUnitRemWorkID, HasMask, HasNestedFilter,
     UnionFilteringType, ShouldIgnoreDefaultReportingUnit, LazyLoading)
VALUES (950, N'AutoReportRecipients_Main', 950, 1, NULL, NULL, NULL, 1, 1);
SET IDENTITY_INSERT dbo.T_CONTROL_Report OFF;

SET IDENTITY_INSERT dbo.T_CONTROL_Report_DataSource ON;
INSERT INTO dbo.T_CONTROL_Report_DataSource (ReportDataSourceID, DataSource, ReportID)
VALUES (9501, N'V_Autoreport_Recipients', 950),
       (9502, N'V_Autoreport_DropdownValues', 950);
SET IDENTITY_INSERT dbo.T_CONTROL_Report_DataSource OFF;

SET IDENTITY_INSERT dbo.T_CONTROL_Report_DataSourceColumns ON;
INSERT INTO dbo.T_CONTROL_Report_DataSourceColumns
    (ReportDataSourceColumnsID, ColumnName, DataType, Displayed, Sortable, Filterable,
     ColumnNameTranslationKey, LineBreak, ColumnStyle, NumberLocaleFormat, CurrencyTK,
     Editable, ReportDataSourceID, DisplayOrder, ColorCoded, OrderBy, OrderParameter,
     IsPrimaryKey, ValueSourceColumnId)
VALUES
    (950100, N'RowID',             N'numeric',   0, 1, 1, N'RowId',              NULL, NULL, NULL, NULL, 0, 9501, 0, NULL, 0, NULL, 1, NULL),
    (950101, N'email',             N'string',    1, 1, 1, N'TN_Email',           NULL, NULL, NULL, NULL, 1, 9501, 1, NULL, 1, N'ASC', NULL, NULL),
    (950102, N'brand_name',        N'dropdown',  1, 1, 1, N'TN_Brand',           NULL, NULL, NULL, NULL, 1, 9501, 2, NULL, 0, NULL, NULL, 950201),
    (950103, N'report_week',       N'dropdown',  1, 1, 1, N'TN_Berichtswoche',   NULL, NULL, NULL, NULL, 1, 9501, 3, NULL, 0, NULL, NULL, 950202),
    (950104, N'comparison_week',   N'dropdown',  1, 1, 1, N'TN_Abgleichswoche',  NULL, NULL, NULL, NULL, 1, 9501, 4, NULL, 0, NULL, NULL, 950203),
    (950105, N'send_now',          N'boolean',   1, 1, 1, N'TN_SendNow',         NULL, NULL, NULL, NULL, 1, 9501, 5, NULL, 0, NULL, NULL, NULL),
    (950106, N'last_report_time',  N'datetime',  1, 1, 1, N'TN_LastReportTime',  NULL, NULL, NULL, NULL, 0, 9501, 6, NULL, 0, NULL, NULL, NULL),
    (950201, N'brand_name',        N'string',    0, 1, 0, N'TN_Brand',           NULL, NULL, NULL, NULL, 0, 9502, 1, NULL, 1, N'ASC', NULL, NULL),
    (950202, N'report_week',       N'string',    0, 0, 0, N'TN_Berichtswoche',   NULL, NULL, NULL, NULL, 0, 9502, 2, NULL, 2, N'ASC', NULL, NULL),
    (950203, N'comparison_week',   N'string',    0, 0, 0, N'TN_Abgleichswoche',  NULL, NULL, NULL, NULL, 0, 9502, 3, NULL, 2, N'ASC', NULL, NULL),
    (950204, N'sort_date',         N'date',      0, 0, 0, NULL,                  NULL, NULL, NULL, NULL, 0, 9502, 4, NULL, 0, NULL, NULL, NULL);
SET IDENTITY_INSERT dbo.T_CONTROL_Report_DataSourceColumns OFF;

INSERT INTO dbo.T_CONTROL_Report_DataSourceColumnsValidation
    (ReportDataSourceColumnsID, Mandatory, ValidationMappingID, ValidationValue, ErrorTranslationKey)
VALUES
    (950101, 1, 3, NULL, N'TN_ValueRequired'),
    (950101, 1, 2, N'^[^@\s]+@[^@\s]+\.[^@\s]+$', N'TN_EmailValidationAutoReport'),
    (950102, 1, 3, NULL, N'TN_ValueRequired'),
    (950103, 1, 3, NULL, N'TN_ValueRequired'),
    (950104, 1, 3, NULL, N'TN_ValueRequired');

INSERT INTO dbo.T_CONTROL_Report_DataSourceColumnsFormatting
    (Style, Icon, Value, MappingType, ReportDataSourceColumnsID)
VALUES
    (N'color:black', N'fa fa-check',    N'1', N'Equal', 950105),
    (N'color:black', N'fa fa-square-o', N'0', N'Equal', 950105);

SET IDENTITY_INSERT dbo.T_CONTROL_Layout_Tiles ON;
INSERT INTO dbo.T_CONTROL_Layout_Tiles
    (TileID, TileName, [Order], Display, TitleTK, HelpTextTK, GridHeight,
     HelperTitleTK, HelperTitleUnitTK, ReportID, ReportDataSourceID, TileTypeID)
VALUES
    (9501, N'AutoReportRecipients_Main_Info', 1, 1, N'TN_AutoReportRecipients_Main_Info_Titel',
     NULL, N'grid-item-heavier', NULL, NULL, 950, NULL, 7),
    (9503, N'AutoReportRecipients_Main_Picture', 2, 1, N'TN_AutoReportRecipients_Main_Picture_Titel',
     N'TN_Helptext_AutoReportRecipients_Main_Picture', N'grid-item-heavier', NULL, NULL, 950, NULL, 7),
    (9502, N'AutoReportRecipients_Main_Table', 3, 1, N'TN_AutoReportRecipients_Main_Table_Titel',
     N'TN_Helptext_AutoReportRecipients_Main_Table', N'grid-item-tallest', NULL, NULL, 950, 9501, 2);
SET IDENTITY_INSERT dbo.T_CONTROL_Layout_Tiles OFF;

SET IDENTITY_INSERT dbo.T_CONTROL_Layout_Text ON;
INSERT INTO dbo.T_CONTROL_Layout_Text (TextId, TileID, Content)
VALUES (9501, 9501, N'TN_AutoReportRecipients_Main_Info'),
       (9503, 9503, N'<div align="left"><img alt="Not Found" src="https://volkswagen-net.de/wikis/download/attachments/2755133687/VW_auto_tutorial_DE1.png?version=1&modificationDate=1796133562932&api=v2" width="63%" height="50%"></div>
<p><br></p>');
SET IDENTITY_INSERT dbo.T_CONTROL_Layout_Text OFF;

SET IDENTITY_INSERT dbo.T_CONTROL_Layout_Table ON;
INSERT INTO dbo.T_CONTROL_Layout_Table
    (TableID, ReportID, HasCheckbox, NoRowsCheckedTranslationKey, RowsCheckedTranslationKey,
     ColumnToAllowSelection, HasPagination, SelectionIcon, ReportDataSourceID,
     HasAuditing, HasColumnFilter, HasColumnFilterDynamicWidth, TileID)
VALUES (9501, 950, 0, NULL, NULL, NULL, 1, NULL, 9501, 0, 1, 1, 9502);
SET IDENTITY_INSERT dbo.T_CONTROL_Layout_Table OFF;

-- OptionID 30 is TablePageSize and must be numeric; a claim string here breaks the grid.
-- One row per (TileID, OptionID): duplicates make the table tile unreadable for the API
-- (GetReportTile), and the save then fails with HTTP 500. Hence insert-if-missing only.
DECLARE @tile_options TABLE (TileID INT, OptionID INT, Value NVARCHAR(MAX));
INSERT INTO @tile_options (TileID, OptionID, Value)
VALUES (9502, 7,  N'1'),
       (9502, 17, N'ConfirmationDialogDelete'),
       (9502, 27, N'AutoReportRecipientsClaim'),
       (9502, 28, N'AutoReportRecipientsClaim'),
       (9502, 29, N'AutoReportRecipientsClaim'),
       (9502, 30, N'10');

INSERT INTO dbo.T_CONTROL_Layout_TileOption (TileID, OptionID, Value)
SELECT o.TileID, o.OptionID, o.Value
FROM @tile_options o
WHERE NOT EXISTS (SELECT 1 FROM dbo.T_CONTROL_Layout_TileOption t
                  WHERE t.TileID = o.TileID AND t.OptionID = o.OptionID);

-- Existing rows: keep the configured value in sync (no duplicates are created).
UPDATE t
   SET Value = o.Value
  FROM dbo.T_CONTROL_Layout_TileOption t
  JOIN @tile_options o ON o.TileID = t.TileID AND o.OptionID = t.OptionID
 WHERE t.Value <> o.Value;

DECLARE @tk TABLE (
    LanguageCode NVARCHAR(5),
    TranslationKey NVARCHAR(200),
    Value NVARCHAR(MAX)
);
INSERT INTO @tk (LanguageCode, TranslationKey, Value)
VALUES
    (N'EN', N'TN_AutoReportRecipients_Main_Titel', N'Auto Report Settings'),
    (N'DE', N'TN_AutoReportRecipients_Main_Titel', N'Auto Report Einstellungen'),
    (N'EN', N'TN_AutoReportRecipients_Main_Info_Titel', N'Information'),
    (N'DE', N'TN_AutoReportRecipients_Main_Info_Titel', N'Information'),
    (N'EN', N'TN_AutoReportRecipients_Main_Table_Titel', N'Auto Report Configuration'),
    (N'DE', N'TN_AutoReportRecipients_Main_Table_Titel', N'Auto Report Konfiguration'),
    (N'EN', N'TN_AutoReportRecipients_Main_Picture_Titel', N'Tutorial to configure the auto report'),
    (N'DE', N'TN_AutoReportRecipients_Main_Picture_Titel', N'Anleitung zum Anlegen einer neuen Konfiguration'),
    (N'EN', N'TN_Helptext_AutoReportRecipients_Main_Picture', N'Step for step instruction to add a new row and to receive the configured auto report'),
    (N'DE', N'TN_Helptext_AutoReportRecipients_Main_Picture', N'Schritt für Schritt Anleitung zum Anlegen einer neuen Zeile und zum Anfordern eines Auto Reports'),
    (N'EN', N'TN_Helptext_AutoReportRecipients_Main_Table', N'Brand, reporting week and comparison week must be chosen from the allowed values.'),
    (N'DE', N'TN_Helptext_AutoReportRecipients_Main_Table', N'Marke, Berichtswoche und Vergleichswoche müssen aus den erlaubten Werten gewählt werden.'),
    (N'EN', N'TN_AutoReportRecipients_Main_Info', N'<p><br></p>

    <big>

    <p>Using this table, you can request a <strong>Control Center report for a specific reporting week and purchasing organization</strong>. Each user can configure the report individually and will receive it <strong>by email within five minutes</strong>.</p>

    <br>

    <p>To create a new entry or edit an existing entry, follow these three steps:</p>

    <br>

    <p><strong>Step 1:</strong></p>

    <p>Use the button in the top-right corner to switch to <strong>Edit Mode</strong>.</p>

    <br>

    <p><strong>Step 2:</strong></p>

    <p>Use the <strong>plus icon</strong> to add a new row or edit an existing entry. Enter your <strong>email address</strong> and select the <strong>purchasing organization, reporting week, comparison week, and language</strong>.</p>

    <br>

    <p><strong>Step 3:</strong></p>

    <p>Activate <strong>“Request Report”</strong> and <strong>save</strong> the configuration using the <strong>save icon</strong> in the top-right corner. You should then see your configured entry with a check mark under <strong>“Request Report”</strong>. The report will be sent by email within approximately <strong>five minutes</strong>. Once the report has been successfully sent, the request will be reset automatically and the date under <strong>“Last Sent”</strong> will be updated.</p>

    <br>

    <p><strong>Note:</strong> Please only edit your own entries.</p>

    </big>

    <p><br></p>

    <h3><br></h3>'),
    (N'DE', N'TN_AutoReportRecipients_Main_Info', N'<p><br></p>

    <big>

    <p>Über diese Tabelle können Sie eine <strong>Control-Center-Auswertung für eine bestimmte Berichtswoche und Einkaufsorganisation anfordern</strong>. Jeder Nutzer kann seine Auswertung individuell konfigurieren und erhält den Bericht <strong>innerhalb von fünf Minuten per E-Mail</strong>.</p>

    <br>

    <p>Wenn Sie einen neuen Eintrag anlegen oder einen bestehenden Eintrag bearbeiten möchten, folgen Sie diesen drei Schritten:</p>

    <br>

    <p><strong>Schritt 1:</strong></p>
    <p>Wechseln Sie über die Schaltfläche oben rechts in den <strong>Editier-Modus</strong>.</p>

    <br>

    <p><strong>Schritt 2:</strong></p>
    <p>Fügen Sie über das <strong>Plus-Symbol</strong> eine neue Zeile hinzu oder bearbeiten Sie einen bestehenden Eintrag. Geben Sie Ihre <strong>E-Mail-Adresse</strong> ein und wählen Sie <strong>Einkaufsorganisation, Berichtswoche, Vergleichswoche und Sprache</strong> aus.</p>

    <br>

    <p><strong>Schritt 3:</strong></p>
    <p>Aktivieren Sie <strong>„Auswertung anfordern“</strong> und <strong>speichern </strong> Sie die Konfiguration über das <strong>Speichern-Symbol</strong> oben rechts. Anschließend sollten sie Ihren Konfigurierten Eintrag sehen mit einem Haken bei Auswertung anfordern. Der Bericht wird anschließend innerhalb von etwa <strong>fünf Minuten</strong> per E-Mail versendet. Nach erfolgreichem Versand wird die Anforderung automatisch zurückgesetzt und das Datum unter <strong>„Letzter Versand“</strong> aktualisiert.</p>

    <br>

    <p><strong>Hinweis:</strong> Bitte bearbeiten Sie nur Ihre eigenen Einträge.</p>

    </big>

    <p><br></p>

    <h3><br></h3>'),
    (N'EN', N'TN_Brand', N'Purchasing organization'),
    (N'DE', N'TN_Brand', N'Einkaufsorganisation'),
    (N'EN', N'TN_Berichtswoche', N'Reporting week'),
    (N'DE', N'TN_Berichtswoche', N'Berichtswoche'),
    (N'EN', N'TN_Abgleichswoche', N'Comparison week'),
    (N'DE', N'TN_Abgleichswoche', N'Vergleichswoche'),
    (N'EN', N'TN_SendNow', N'Send report'),
    (N'DE', N'TN_SendNow', N'Auswertung anfordern'),
    (N'EN', N'TN_LastReportTime', N'Last sent'),
    (N'DE', N'TN_LastReportTime', N'Letzter Versand'),
    (N'EN', N'TN_InvalidBrand', N'Please choose a brand from the list.'),
    (N'DE', N'TN_InvalidBrand', N'Bitte wählen Sie eine Marke aus der Liste.'),
    (N'EN', N'TN_InvalidWeek', N'Please choose a week from the list.'),
    (N'DE', N'TN_InvalidWeek', N'Bitte wählen Sie eine Woche aus der Liste.'),
    (N'EN', N'TN_EmailValidationAutoReport', N'Please enter a valid e-mail address.'),
    (N'DE', N'TN_EmailValidationAutoReport', N'Bitte tragen Sie eine gültige E-Mail-Adresse ein.'),
    (N'EN', N'TN_InvalidSelection', N'Invalid selection'),
    (N'DE', N'TN_InvalidSelection', N'Ungültige Auswahl');

DELETE t
FROM Translation.dbo.Translation t
JOIN @tk k ON k.LanguageCode = t.LanguageCode AND k.TranslationKey = t.TranslationKey;

INSERT INTO Translation.dbo.Translation (LanguageCode, TranslationKey, Value, IsPublic)
SELECT LanguageCode, TranslationKey, Value, 0 FROM @tk;

COMMIT TRANSACTION;
GO

-- Run after creating the report and before opening the page in the frontend.
SELECT ReportDataSourceColumnsID, ColumnName, DataType, ValueSourceColumnId, OrderBy, OrderParameter
FROM dbo.T_CONTROL_Report_DataSourceColumns
WHERE ReportDataSourceID IN (9501, 9502)
ORDER BY ReportDataSourceColumnsID;
GO

-- Must return no rows: every (TileID, OptionID) of the table tile exists exactly once.
-- A duplicate here breaks loading and saving rows in the frontend (HTTP 500).
SELECT TileID, OptionID, COUNT(*) AS row_count
FROM dbo.T_CONTROL_Layout_TileOption
WHERE TileID IN (9501, 9502, 9503)
GROUP BY TileID, OptionID
HAVING COUNT(*) > 1;
GO

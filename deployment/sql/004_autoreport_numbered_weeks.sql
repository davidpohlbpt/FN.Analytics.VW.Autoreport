-- Upgrade an existing installation to the numbered week dropdowns.
--
-- Before: report_week/comparison_week offered 'LAUFKENNUNG (LAUF_KW)' plus the extra option
--         'Aktuelle Woche <LAUFKENNUNG> (<LAUF_KW>)', sorted alphabetically.
-- After:  every run from T_RESULT_Leitstand_Overview, newest AnalyseZeitpunkt first, labelled
--         '01: LAUFKENNUNG (LAUF_KW)', '02: ...'. No 'Aktuelle Woche' option any more.
--
-- Idempotent: safe to run again (it re-creates the view/function, re-applies the same
-- sort config and only rewrites rows that are not in the numbered format yet).
-- Prerequisite: 001_autoreport_core.sql and 002_autoreport_frontend.sql are deployed.

USE ReportDB;
GO

-- 1. Ranking prefix stripper, used by vw-autoreport-detect to compare and log selections
--    without the display prefix ('03: V01-B (46/2025)' -> 'V01-B (46/2025)').
CREATE OR ALTER FUNCTION dbo.fn_AutoreportRunLabel(@value NVARCHAR(50))
RETURNS NVARCHAR(50)
AS
BEGIN
    DECLARE @text NVARCHAR(50) = LTRIM(RTRIM(@value));
    -- Legacy 'Aktuelle Woche <LAUFKENNUNG> (<LAUF_KW>)' denotes the latest run
    IF @text LIKE N'Aktuelle Woche%'
        SET @text = LTRIM(SUBSTRING(@text, LEN(N'Aktuelle Woche') + 1, 50));
    IF @text LIKE '%[0-9]:%' AND SUBSTRING(@text, CHARINDEX(N':', @text) + 1, 1) = N' '
        SET @text = LTRIM(SUBSTRING(@text, CHARINDEX(N':', @text) + 1, 50));
    RETURN @text;
END;
GO

-- 2. The dropdown values, now numbered by AnalyseZeitpunkt (newest = 01). Includes the
--    'language' column of the DE/EN dropdown, so 003_autoreport_english.sql must be applied.
IF COL_LENGTH(N'control.T_Control_Autoreport_Recipients', N'language') IS NULL
BEGIN
    THROW 50110, 'Run 003_autoreport_english.sql before this script: this installation has no report language.', 1;
END;
GO

CREATE OR ALTER VIEW dbo.V_Autoreport_DropdownValues
AS
WITH runs AS (
    SELECT AnalyseZeitpunkt,
           CAST(CONCAT(LTRIM(RTRIM(MAX(LAUFKENNUNG))), N' (',
                       LTRIM(RTRIM(MAX(LAUF_KW))), N')') AS NVARCHAR(50)) AS run_label
    FROM dbo.T_RESULT_Leitstand_Overview
    WHERE LAUFKENNUNG IS NOT NULL AND LAUF_KW IS NOT NULL
    GROUP BY AnalyseZeitpunkt
),
ranked AS (
    SELECT AnalyseZeitpunkt, run_label,
           CAST(ROW_NUMBER() OVER (ORDER BY AnalyseZeitpunkt DESC) AS INT) AS run_index
    FROM runs
),
labelled AS (
    SELECT AnalyseZeitpunkt, run_index,
           CAST(CONCAT(FORMAT(run_index, N'00'), N': ', run_label) AS NVARCHAR(50)) AS run_label
    FROM ranked
)
SELECT CAST(b.brand_name AS NVARCHAR(200)) AS brand_name,
       CAST(NULL AS NVARCHAR(50)) AS report_week,
       CAST(NULL AS NVARCHAR(50)) AS comparison_week,
       CAST(NULL AS NVARCHAR(2)) AS language,
       CAST(0 AS BIT) AS IsDeleted,
       CAST(NULL AS DATE) AS sort_date
FROM control.T_Control_Autoreport_Brands b
WHERE b.is_active = 1
UNION ALL
SELECT NULL, l.run_label, NULL, NULL, CAST(0 AS BIT), CAST(l.AnalyseZeitpunkt AS DATE)
FROM labelled l
UNION ALL
SELECT NULL, NULL, l.run_label, NULL, CAST(0 AS BIT), CAST(l.AnalyseZeitpunkt AS DATE)
FROM labelled l
UNION ALL
SELECT DISTINCT NULL, NULL, NULL, t.language, CAST(0 AS BIT), CAST(NULL AS DATE)
FROM control.T_Control_Autoreport_Templates t
WHERE t.is_active = 1;
GO

-- 3. Sort the dropdowns by the label. The labels are zero-padded and ascending ('01: ' ...
--    '17: '), so alphabetical order equals chronological order, newest first. A view cannot
--    carry an order, hence the data source configuration.
UPDATE c
   SET OrderBy = 2, OrderParameter = N'ASC'
  FROM dbo.T_CONTROL_Report_DataSourceColumns c
 WHERE c.ReportDataSourceID = 9502
   AND c.ColumnName IN (N'report_week', N'comparison_week');
GO

-- 4. Rewrite saved selections to the numbered label. The index of a run shifts when a newer
--    snapshot arrives, so a saved selection is mapped through the label it denotes
--    (the laufkennung plus week), not through the number it had when it was chosen.
SET XACT_ABORT ON;
BEGIN TRANSACTION;

DECLARE @map TABLE (run_label NVARCHAR(50) PRIMARY KEY, numbered NVARCHAR(50) NOT NULL);

-- 'NN: LAUFKENNUNG (LAUF_KW)' -> 'LAUFKENNUNG (LAUF_KW)' (the view's report_week column)
INSERT INTO @map (run_label, numbered)
SELECT dbo.fn_AutoreportRunLabel(d.report_week), MIN(d.report_week)
FROM dbo.V_Autoreport_DropdownValues d
WHERE d.report_week IS NOT NULL
GROUP BY dbo.fn_AutoreportRunLabel(d.report_week);

-- A bare legacy 'Aktuelle Woche' means 'the newest run', i.e. the option that sorts first
-- ('01: ...'). Guarded by IF: an aggregate over an empty set returns one NULL row.
IF EXISTS (SELECT 1 FROM control.T_Control_Autoreport_Recipients r
           WHERE LTRIM(RTRIM(r.report_week)) = N'Aktuelle Woche')
BEGIN
    INSERT INTO @map (run_label, numbered)
    SELECT TOP (1) N'', d.report_week
    FROM dbo.V_Autoreport_DropdownValues d
    WHERE d.report_week IS NOT NULL
    ORDER BY d.report_week ASC;
END;

UPDATE r
   SET report_week = m.numbered
  FROM control.T_Control_Autoreport_Recipients r
  JOIN @map m ON m.run_label = dbo.fn_AutoreportRunLabel(r.report_week)
 WHERE r.report_week <> m.numbered;

UPDATE r
   SET comparison_week = m.numbered
  FROM control.T_Control_Autoreport_Recipients r
  JOIN @map m ON m.run_label = dbo.fn_AutoreportRunLabel(r.comparison_week)
 WHERE r.comparison_week <> m.numbered;

COMMIT TRANSACTION;
GO

-- Verification (read-only):
--   the numbered options, newest first
SELECT TOP 5 report_week, sort_date FROM dbo.V_Autoreport_DropdownValues
WHERE report_week IS NOT NULL ORDER BY report_week;
--   rows still holding a value the dropdowns no longer offer (run not in the data, or a
--   week/date written by hand). Update these by hand before relying on the editor.
SELECT id, report_week, comparison_week
FROM control.T_Control_Autoreport_Recipients
WHERE report_week NOT LIKE N'[0-9][0-9]: %'
   OR comparison_week NOT LIKE N'[0-9][0-9]: %';
GO

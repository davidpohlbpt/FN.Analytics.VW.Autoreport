-- Additional per-KPI explanation: {kpi_explanation2} on overview and COM slides.
--
-- Before: T_Control_Autoreport_KpiMetrics had one explanation per KPI
--         (explanation_text_de / explanation_text_en -> {kpi_explanation}, prefixed with '* ').
-- After:  two optional columns hold a longer note per deck language
--         (additional_explanation_text_de / _en -> {kpi_explanation2}, plain sentence).
--         Only KPIs with a value show the shape; an empty value removes it again.
--
-- Prerequisite: 001_autoreport_core.sql, 002_autoreport_frontend.sql and
--               003_autoreport_english.sql are deployed.
-- Idempotent: safe to re-run (every change is guarded by a COL_LENGTH check).
--
-- No text is seeded on purpose: the wording is maintained per KPI, e.g.
--     UPDATE control.T_Control_Autoreport_KpiMetrics
--        SET additional_explanation_text_de = N'...',
--            additional_explanation_text_en = N'...'
--      WHERE kpi_key = N'rote_bka';
--
-- Deploy this script together with the code: before the columns exist the renderer logs a
-- warning and leaves {kpi_explanation2} empty, it does not lose the other KPI metrics.

USE ReportDB;
GO

IF OBJECT_ID(N'control.T_Control_Autoreport_KpiMetrics', N'U') IS NULL
    THROW 50400, 'Run 001_autoreport_core.sql before this script: control.T_Control_Autoreport_KpiMetrics is missing.', 1;
GO

-- A THROW only stops its own batch, so the ALTERs re-check the table as well.
IF OBJECT_ID(N'control.T_Control_Autoreport_KpiMetrics', N'U') IS NOT NULL
BEGIN
    IF COL_LENGTH(N'control.T_Control_Autoreport_KpiMetrics', N'additional_explanation_text_de') IS NULL
        ALTER TABLE control.T_Control_Autoreport_KpiMetrics
            ADD additional_explanation_text_de NVARCHAR(1000) NULL;

    IF COL_LENGTH(N'control.T_Control_Autoreport_KpiMetrics', N'additional_explanation_text_en') IS NULL
        ALTER TABLE control.T_Control_Autoreport_KpiMetrics
            ADD additional_explanation_text_en NVARCHAR(1000) NULL;
END;
GO

-- Read-only verification: both columns exist, no text filled yet
SELECT c.name, t.name AS type_name, c.max_length, c.is_nullable
FROM sys.columns c
JOIN sys.types t ON t.user_type_id = c.user_type_id
WHERE c.object_id = OBJECT_ID(N'control.T_Control_Autoreport_KpiMetrics')
  AND c.name LIKE N'additional_explanation_text%'
ORDER BY c.name;

SELECT kpi_key, additional_explanation_text_de, additional_explanation_text_en
FROM control.T_Control_Autoreport_KpiMetrics
WHERE is_active = 1
ORDER BY kpi_key;
GO

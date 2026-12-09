Attribute VB_Name = "InsuranceTools"
' Homeowners Insurance Risk Analytics workbook - macros (synthetic data).
' RunAll: point Power Query at ..\data\excel_feed, refresh every query table and PivotTable,
'         recalculate, highlight states above the portfolio loss ratio, export validation values.
' Macros read local CSV files and write one CSV next to the workbook. No network access, no registry changes.
Option Explicit

Private Const PARAM_SUFFIX As String = " meta [IsParameterQuery=true, Type=""Text"", IsParameterQueryRequired=true]"

Public Sub RunAll()
    If Not RefreshAll() Then Exit Sub
    HighlightStateLossRatios
    ExportValidationValues
End Sub

Public Function RefreshAll() As Boolean
    Dim fso As Object, folder As String, ws As Worksheet, lo As ListObject, pc As PivotCache
    Set fso = CreateObject("Scripting.FileSystemObject")
    folder = fso.GetAbsolutePathName(ThisWorkbook.Path & "\..\data\excel_feed") & "\"
    If Not fso.FileExists(folder & "monthly_exposure.csv") Then
        MsgBox "CSV feed not found in " & folder & vbCrLf & "Run:  python -m src.export_excel_feed", vbExclamation
        RefreshAll = False
        Exit Function
    End If
    ThisWorkbook.Queries("DataFolder").Formula = """" & folder & """" & PARAM_SUFFIX

    Application.ScreenUpdating = False
    For Each ws In ThisWorkbook.Worksheets
        For Each lo In ws.ListObjects
            If lo.SourceType = xlSrcQuery Then
                lo.QueryTable.BackgroundQuery = False
                lo.QueryTable.Refresh False
            End If
        Next lo
    Next ws
    For Each pc In ThisWorkbook.PivotCaches
        pc.Refresh
    Next pc
    Application.CalculateFull
    ThisWorkbook.Worksheets("Settings").Range("LastRefreshed").Value = Now
    Application.ScreenUpdating = True
    RefreshAll = True
End Function

Public Sub HighlightStateLossRatios()
    ' Orange fill for states whose 24-month loss ratio exceeds the portfolio loss ratio.
    Dim rng As Range, fc As FormatCondition
    Set rng = ThisWorkbook.Worksheets("Metrics").ListObjects("StateMetrics").ListColumns("loss_ratio").DataBodyRange
    rng.FormatConditions.Delete
    Set fc = rng.FormatConditions.Add(Type:=xlExpression, Formula1:="=" & rng.Cells(1, 1).Address(False, False) & ">PortfolioLossRatio")
    fc.Interior.Color = RGB(253, 214, 191)
    fc.Font.Bold = True
End Sub

Public Sub ExportValidationValues()
    ' Writes check,key,value rows read by src/validate_results.py (Excel column of the validation report).
    Dim lo As ListObject, r As ListRow, f As Integer, path As String
    Set lo = ThisWorkbook.Worksheets("Validation").ListObjects("ValidationValues")
    path = ThisWorkbook.Path & "\excel_validation_values.csv"
    f = FreeFile
    Open path For Output As #f
    Print #f, "check,key,value"
    For Each r In lo.ListRows
        Print #f, r.Range(1, 1).Value & "," & r.Range(1, 2).Value & "," & Trim$(Str$(r.Range(1, 3).Value2))
    Next r
    Close #f
End Sub

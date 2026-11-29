# Kaynak kodu ve ekran envanteri

Bu dizin, 29 Kasım 2026 tarihinde çalışma ağacında bulunan uygulama kodunun kapsamını gösterir. Her kaynak satırı ilgili dosyayı açar. Bir bileşenin listelenmesi, her etkileşimin tarayıcıda denendiği anlamına gelmez. İşlev ve uyumluluk değerlendirmeleri ürün denetimi ile görsel, masaüstü ve yayın matrislerindedir.

## Desktop

| Kaynak | Tanımlı ekran, kontrol, sınıf veya ana sözleşme |
|---|---|
| [api.tsx](../../apps/desktop/src/api.tsx) | `ClientProvider` |
| [App.tsx](../../apps/desktop/src/App.tsx) | `App`, `Shell` |
| [components/DataSourceDialog.tsx](../../apps/desktop/src/components/DataSourceDialog.tsx) | `DataSourceDialog`, `SourceForm` |
| [components/DataView.tsx](../../apps/desktop/src/components/DataView.tsx) | `DataView` |
| [components/DateTableDialog.tsx](../../apps/desktop/src/components/DateTableDialog.tsx) | `DateTableDialog` |
| [components/daxLanguage.ts](../../apps/desktop/src/components/daxLanguage.ts) | `DAX_FUNCTIONS`, `setCompletionModel`, `registerDaxCompletion` |
| [components/ErrorBox.tsx](../../apps/desktop/src/components/ErrorBox.tsx) | `ErrorBox` |
| [components/FormulaBar.tsx](../../apps/desktop/src/components/FormulaBar.tsx) | `FormulaBar` |
| [components/GetDataDialog.tsx](../../apps/desktop/src/components/GetDataDialog.tsx) | `GetDataDialog` |
| [components/JobDialog.tsx](../../apps/desktop/src/components/JobDialog.tsx) | `JobDialog` |
| [components/Navigator.tsx](../../apps/desktop/src/components/Navigator.tsx) | `Navigator` |
| [components/PublishDialog.tsx](../../apps/desktop/src/components/PublishDialog.tsx) | `PublishDialog` |
| [components/ResultGrid.tsx](../../apps/desktop/src/components/ResultGrid.tsx) | `ResultGrid` |
| [components/SqlEditor.tsx](../../apps/desktop/src/components/SqlEditor.tsx) | `SqlEditorHandle`, `SqlEditor` |
| [components/SqlView.tsx](../../apps/desktop/src/components/SqlView.tsx) | `SqlView` |
| [components/ToolIcon.tsx](../../apps/desktop/src/components/ToolIcon.tsx) | `ToolIcon`, `ToolButton` |
| [components/uiconPaths.ts](../../apps/desktop/src/components/uiconPaths.ts) | `uiconPaths` |
| [document.tsx](../../apps/desktop/src/document.tsx) | `DocumentProvider` |
| [main.tsx](../../apps/desktop/src/main.tsx) | `AppErrorBoundary` |
| [model/DataPane.tsx](../../apps/desktop/src/model/DataPane.tsx) | `DataPane` |
| [model/ManageRelationships.tsx](../../apps/desktop/src/model/ManageRelationships.tsx) | `ManageRelationships` |
| [model/ModelContext.tsx](../../apps/desktop/src/model/ModelContext.tsx) | `ColumnPick`, `ModelViewApi`, `ModelViewContext`, `useModelView`, `DRAG_MIME` |
| [model/modelUtils.ts](../../apps/desktop/src/model/modelUtils.ts) | `NODE_WIDTH`, `HEADER_H`, `ROW_H`, `MAX_ROWS`, `Selection`, `TYPE_LABEL`, `TYPE_OPTIONS`, `SUMMARIZE_LABEL`, `FORMAT_PRESETS`, `isNumeric`, `isDate`, `isSummarized`, `nodeHeight`, `relTables`, `relId`, `autoLayout`, `nf` |
| [model/ModelView.tsx](../../apps/desktop/src/model/ModelView.tsx) | `ModelView`, `ModelCanvas` |
| [model/PropertiesPane.tsx](../../apps/desktop/src/model/PropertiesPane.tsx) | `CommitInput`, `Section`, `PropertiesPane` |
| [model/RelationshipDialog.tsx](../../apps/desktop/src/model/RelationshipDialog.tsx) | `Side`, `RelationshipDialog` |
| [model/RelationshipEdge.tsx](../../apps/desktop/src/model/RelationshipEdge.tsx) | `RelationshipEdgeImpl`, `RelationshipEdge` |
| [model/RolesDialog.tsx](../../apps/desktop/src/model/RolesDialog.tsx) | `RolesDialog`, `ViewAsDialog` |
| [model/TableNode.tsx](../../apps/desktop/src/model/TableNode.tsx) | `TableNodeImpl`, `TableNode` |
| [model/TablePreviewDialog.tsx](../../apps/desktop/src/model/TablePreviewDialog.tsx) | `TablePreviewDialog` |
| [model/TableSourceDialog.tsx](../../apps/desktop/src/model/TableSourceDialog.tsx) | `TableSourceDialog` |
| [monaco.ts](../../apps/desktop/src/monaco.ts) | Paket girişleri veya modüle özel yardımcılar |
| [print/DesignPicker.tsx](../../apps/desktop/src/print/DesignPicker.tsx) | `DesignPicker` |
| [print/DetailBandEditor.tsx](../../apps/desktop/src/print/DetailBandEditor.tsx) | `DetailBandEditor`, `DetailRowView` |
| [print/FormLayoutDesigner.tsx](../../apps/desktop/src/print/FormLayoutDesigner.tsx) | `FormLayoutDesigner` |
| [print/FormObjectProperties.tsx](../../apps/desktop/src/print/FormObjectProperties.tsx) | `NumberField`, `DetailPaint`, `FormObjectProperties`, `TableProperties` |
| [print/FormSheet.tsx](../../apps/desktop/src/print/FormSheet.tsx) | `FormSheet` |
| [print/FreeFormArea.tsx](../../apps/desktop/src/print/FreeFormArea.tsx) | `FreeFormArea` |
| [print/LineSurface.tsx](../../apps/desktop/src/print/LineSurface.tsx) | `LineSurface` |
| [print/PagedCanvas.tsx](../../apps/desktop/src/print/PagedCanvas.tsx) | `PagedCanvas` |
| [print/PagedDesigner.tsx](../../apps/desktop/src/print/PagedDesigner.tsx) | `PagedDesigner` |
| [print/pagedModel.ts](../../apps/desktop/src/print/pagedModel.ts) | `bands`, `tools`, `item`, `paperWidth`, `newReport`, `sortBands` |
| [print/PagedProperties.tsx](../../apps/desktop/src/print/PagedProperties.tsx) | `Choice`, `Num`, `RuleFields`, `PagedProperties` |
| [print/PrintDesigner.tsx](../../apps/desktop/src/print/PrintDesigner.tsx) | `PrintDesigner`, `FormEditor` |
| [report/ReportView.tsx](../../apps/desktop/src/report/ReportView.tsx) | `ReportView` |
| [transform/FloemQueryEditor.tsx](../../apps/desktop/src/transform/FloemQueryEditor.tsx) | `FloemQueryEditor` |
| [transform/StepDialog.tsx](../../apps/desktop/src/transform/StepDialog.tsx) | `StepDialog` |
| [transform/steps.ts](../../apps/desktop/src/transform/steps.ts) | `STEP_LABEL`, `TYPE_LABEL`, `typeBadge`, `NUMERIC`, `FILTER_LABEL`, `describeStep`, `parseValue`, `freeName` |

## Web

| Kaynak | Tanımlı ekran, kontrol, sınıf veya ana sözleşme |
|---|---|
| [admin.tsx](../../apps/web/src/admin.tsx) | `ErrorLine`, `MailSettingsPage`, `UsersPage`, `InvitePage` |
| [App.tsx](../../apps/web/src/App.tsx) | `App`, `ErrorPanel`, `Router`, `Login`, `Shell`, `Home`, `WorkspacePage`, `GatewayPage`, `ScheduleForm`, `DatasetRefreshPage`, `HistoryPage`, `HistoryTable`, `ReportPage` |
| [apps.tsx](../../apps/web/src/apps.tsx) | `ErrorLine`, `AppIcon`, `AppsPage`, `AppTiles`, `AppViewerPage`, `AppSetupPage`, `AppAccess` |
| [main.tsx](../../apps/web/src/main.tsx) | Uygulama girişi |
| [security.tsx](../../apps/web/src/security.tsx) | `SecurityPage`, `ErrorLine` |
| [session.tsx](../../apps/web/src/session.tsx) | `SessionProvider`, `Link` |
| [share.tsx](../../apps/web/src/share.tsx) | `ShareDialog`, `InboxPage` |

## Ortak tasarımcı

| Kaynak | Tanımlı ekran, kontrol, sınıf veya ana sözleşme |
|---|---|
| [AnalyticsPane.tsx](../../packages/designer/src/AnalyticsPane.tsx) | `AnalyticsPane` |
| [brand.ts](../../packages/designer/src/brand.ts) | `BrandProduct`, `BrandVariant`, `BRAND_NAMES`, `BRAND_SIZES`, `brandSvg`, `svgData`, `brandPng`, `brandIco` |
| [BrandLibrary.tsx](../../packages/designer/src/BrandLibrary.tsx) | `BrandLibrary` |
| [ComponentLibraryPane.tsx](../../packages/designer/src/ComponentLibraryPane.tsx) | `LibraryDialog`, `BindingForm`, `ComponentLibraryPane` |
| [componentPresets.ts](../../packages/designer/src/componentPresets.ts) | `COMPONENT_PRESETS` |
| [components.ts](../../packages/designer/src/components.ts) | `mergeDefinitions`, `latestDefinitions`, `discoverSlots`, `captureComponent`, `bindingChoices`, `bindingIssues`, `defaultBindings`, `linkSource`, `insertComponent`, `componentOwner`, `repairInstances`, `updateInstances`, `parseComponentFile` |
| [designAudit.ts](../../packages/designer/src/designAudit.ts) | `AuditSeverity`, `AuditCategory`, `AuditTarget`, `DesignFinding`, `DesignMeasurement`, `AuditRuntime`, `formatUnit`, `auditDesign` |
| [DesignerPanels.tsx](../../packages/designer/src/DesignerPanels.tsx) | `DesignerPanels` |
| [DesignInspector.tsx](../../packages/designer/src/DesignInspector.tsx) | `DesignInspector`, `InspectorDialog` |
| [fields.ts](../../packages/designer/src/fields.ts) | `FIELD_MIME`, `FieldPayload`, `isMeasure`, `readPayload`, `usesField` |
| [history.ts](../../packages/designer/src/history.ts) | `DesignHistory` |
| [icons.tsx](../../packages/designer/src/icons.tsx) | `ColumnTypeIcon`, `KeyIcon`, `SigmaIcon`, `CalendarIcon`, `TextIcon`, `NumberIcon`, `BoolIcon`, `CalcIcon`, `HiddenIcon`, `TableIcon`, `DateTableIcon` |
| [index.ts](../../packages/designer/src/index.ts) | Paket girişleri veya modüle özel yardımcılar |
| [LayoutControls.tsx](../../packages/designer/src/LayoutControls.tsx) | `LayoutControls` |
| [layoutEditing.ts](../../packages/designer/src/layoutEditing.ts) | `canGroup`, `groupSelection`, `ungroup`, `reparent`, `deleteSelection`, `duplicateSelection`, `selectionTarget`, `transformSelection`, `reorderSibling`, `Alignment`, `alignSelection` |
| [PageCanvas.tsx](../../packages/designer/src/PageCanvas.tsx) | `PageCanvas` |
| [PageLayoutControls.tsx](../../packages/designer/src/PageLayoutControls.tsx) | `PageLayoutControls` |
| [ReportDesigner.tsx](../../packages/designer/src/ReportDesigner.tsx) | `ReportDesigner` |
| [ReportPanes.tsx](../../packages/designer/src/ReportPanes.tsx) | `Well`, `Section`, `AppearancePanel`, `ActionOptions`, `ActionPanel`, `RowActionPanel`, `FormatPanel`, `PageSettings`, `VisualizationsPane`, `FieldsPane` |
| [RichTextEditor.tsx](../../packages/designer/src/RichTextEditor.tsx) | `RichTextEditor` |
| [RuntimePanel.tsx](../../packages/designer/src/RuntimePanel.tsx) | `SourcePicker`, `Output`, `RuntimePanel`, `RepeaterSettings` |
| [ScenarioPane.tsx](../../packages/designer/src/ScenarioPane.tsx) | `ScenarioPane` |
| [useDesignMeasurements.ts](../../packages/designer/src/useDesignMeasurements.ts) | `measureDesign`, `useDesignMeasurements` |
| [VisualTypeIcon.tsx](../../packages/designer/src/VisualTypeIcon.tsx) | `VisualTypeIcon` |
| [wells.ts](../../packages/designer/src/wells.ts) | `WELL_MIME`, `WellDrag`, `wellItems`, `setWell`, `readWellDrag`, `moveWellItem` |

## Ortak görüntüleyici

| Kaynak | Tanımlı ekran, kontrol, sınıf veya ana sözleşme |
|---|---|
| [ActionGlyph.tsx](../../packages/report/src/ActionGlyph.tsx) | `ActionGlyph` |
| [AgDataGrid.tsx](../../packages/report/src/AgDataGrid.tsx) | `AgDataGrid` |
| [BindingRuntime.tsx](../../packages/report/src/BindingRuntime.tsx) | `BindingProvider`, `RuntimeFrame` |
| [charts.tsx](../../packages/report/src/charts.tsx) | `EChart`, `CategoryChart`, `FunnelVisual`, `PieChartVisual` |
| [charts2.tsx](../../packages/report/src/charts2.tsx) | `ScatterVisual`, `TreemapVisual`, `HeatmapVisual`, `WaterfallVisual`, `GaugeVisual` |
| [ContextMenu.tsx](../../packages/report/src/ContextMenu.tsx) | `ContextMenu` |
| [dataBindings.ts](../../packages/report/src/dataBindings.ts) | `DATA_ICONS`, `DataStatus`, `RowData`, `sameValueRef`, `sourceQuery`, `rowIndex`, `sourceResult`, `bindingOutput`, `outputPatch`, `appearancePatch`, `rowTemplate`, `windowRange` |
| [diagnostics.tsx](../../packages/report/src/diagnostics.tsx) | `DiagnosticProvider`, `DiagnosticVisual` |
| [GridIcon.tsx](../../packages/report/src/GridIcon.tsx) | `GridIcon`, `GridOptionButton` |
| [gridPaging.ts](../../packages/report/src/gridPaging.ts) | `GRID_EXPORT_LIMIT`, `GRID_PDF_LIMIT`, `gridPageSize`, `gridColumnFilters`, `collectGridPages` |
| [ImportCompatibility.tsx](../../packages/report/src/ImportCompatibility.tsx) | `Findings`, `AuditDialog`, `ImportCompatibility` |
| [index.ts](../../packages/report/src/index.ts) | `createPrintFormPdf` |
| [layout.ts](../../packages/report/src/layout.ts) | `Rect`, `containerDefaults`, `containerOptions`, `ancestors`, `lockedInLayout`, `visibleInLayout`, `visibleInDesigner`, `selectionRoots`, `descendants`, `rectUnion`, `ResolvedLayout`, `resolvePageLayout`, `inheritedLayoutStyle` |
| [lineage.ts](../../packages/report/src/lineage.ts) | `TraceNode`, `TraceEdge`, `TraceResult`, `traceLimits`, `sameTraceField`, `traceKey`, `traceNeighborhood` |
| [LineageVisual.tsx](../../packages/report/src/LineageVisual.tsx) | `LineageVisual` |
| [matrix.tsx](../../packages/report/src/matrix.tsx) | `MatrixVisual`, `ProgressVisual` |
| [matrixExcel.ts](../../packages/report/src/matrixExcel.ts) | `hierarchyExcelBlob` |
| [matrixExport.ts](../../packages/report/src/matrixExport.ts) | `MatrixExportRow`, `matrixHeaderLayout`, `matrixExcelLayout` |
| [metricEvidence.ts](../../packages/report/src/metricEvidence.ts) | `readMetricEvidence` |
| [pageAppearance.ts](../../packages/report/src/pageAppearance.ts) | `transparentColor`, `pageBaseColor`, `pageBackground`, `pageImageStyle`, `initialZoom` |
| [pagedHtml.ts](../../packages/report/src/pagedHtml.ts) | `pagedHtml` |
| [PagedViewer.tsx](../../packages/report/src/PagedViewer.tsx) | `PagedViewer` |
| [pageLayouts.ts](../../packages/report/src/pageLayouts.ts) | `layoutFormatKeys`, `choosePageLayout`, `resolvePageVariant`, `prunePageLayouts`, `pruneReportLayouts`, `editPageVariant`, `createPageLayout` |
| [pdfEngine.ts](../../packages/report/src/pdfEngine.ts) | Paket girişleri veya modüle özel yardımcılar |
| [printFormPdf.ts](../../packages/report/src/printFormPdf.ts) | `printFormPdf` |
| [processValues.ts](../../packages/report/src/processValues.ts) | `toleranceState` |
| [RepeaterVisual.tsx](../../packages/report/src/RepeaterVisual.tsx) | `RepeaterVisual`, `RowTemplate` |
| [reportJourney.ts](../../packages/report/src/reportJourney.ts) | `journeyFilters`, `JOURNEY_LIMIT`, `rememberJourney`, `journeySlicers` |
| [reportUtils.ts](../../packages/report/src/reportUtils.ts) | `GRID`, `WellKey`, `WellDef`, `VisualDef`, `VISUAL_DEFS`, `VISUAL_GROUPS`, `groupFields`, `AGG_LABEL`, `valueLabel`, `isNumericType`, `defaultRole`, `defaultAgg`, `newId`, `snap`, `sameField`, `usesColumn`, `formatValue`, `formatCompact`, `SERIES` |
| [ReportViewer.tsx](../../packages/report/src/ReportViewer.tsx) | `ReportViewer` |
| [ReportViewport.tsx](../../packages/report/src/ReportViewport.tsx) | `ReportViewport` |
| [ScenarioContext.tsx](../../packages/report/src/ScenarioContext.tsx) | `ScenarioProvider` |
| [scenarioState.ts](../../packages/report/src/scenarioState.ts) | `scenarioValues`, `scenarioReceiptMatches` |
| [ScenarioVisual.tsx](../../packages/report/src/ScenarioVisual.tsx) | `ProposalPanel`, `ScenarioVisual` |
| [ServerGrid.tsx](../../packages/report/src/ServerGrid.tsx) | `PageNavigation`, `ServerTable`, `ServerTree`, `TreeBranch` |
| [SignalVisual.tsx](../../packages/report/src/SignalVisual.tsx) | `SignalVisual` |
| [tableExport.ts](../../packages/report/src/tableExport.ts) | `TableValue`, `ExcelHeaderCell`, `ExcelHierarchy`, `ExportTable`, `TableExportKind`, `allowedExportKinds`, `tableExportBlob`, `downloadTableBlob` |
| [tablePdf.ts](../../packages/report/src/tablePdf.ts) | `tablePdfBlob` |
| [theme.tsx](../../packages/report/src/theme.tsx) | `ReportThemeScope` |
| [ThemeControls.tsx](../../packages/report/src/ThemeControls.tsx) | `ThemePicker`, `ThemeComparison`, `ReportThemeControls`, `ApplicationThemeControl` |
| [ToleranceVisual.tsx](../../packages/report/src/ToleranceVisual.tsx) | `ToleranceVisual` |
| [usePageLayout.ts](../../packages/report/src/usePageLayout.ts) | `usePageLayout` |
| [useReportJourney.ts](../../packages/report/src/useReportJourney.ts) | `useReportJourney` |
| [useVisualData.ts](../../packages/report/src/useVisualData.ts) | `CHART_CATEGORY_LIMIT`, `MATRIX_ROW_LIMIT`, `QueryFn`, `VisualError`, `supportsDrill`, `drillOf`, `currentAxis`, `buildQuery`, `trendQuery`, `matrixQueries`, `slicerFilters`, `VisualData`, `useVisualData`, `useQueryData`, `MatrixPart`, `MatrixData`, `useMatrixData` |
| [visualActions.ts](../../packages/report/src/visualActions.ts) | `ActionValue`, `safeActionIcon`, `rowActionValue`, `ResolvedVisualAction`, `actionUrl`, `resolveVisualAction`, `runMeasureAction`, `visualIsVisible` |
| [VisualBody.tsx](../../packages/report/src/VisualBody.tsx) | `DrillThroughButton`, `DrillBanner`, `ErrorView`, `TemplateVisual`, `VisualBody`, `VisualBodyContent` |
| [VisualContextMenu.tsx](../../packages/report/src/VisualContextMenu.tsx) | `VisualContextMenu` |
| [VisualErrorBoundary.tsx](../../packages/report/src/VisualErrorBoundary.tsx) | `VisualErrorBoundary` |
| [visuals.tsx](../../packages/report/src/visuals.tsx) | `CardLabel`, `CardVisual`, `TickerVisual`, `ShapeVisual`, `ImageVisual`, `MultiCard`, `KpiVisual`, `TrendStrip`, `TextVisual`, `Slicer`, `ListSlicer`, `RangeSlicer` |
| [visualStyle.ts](../../packages/report/src/visualStyle.ts) | `visualStyle`, `visualMotion` |

## İstemci ve veri sözleşmeleri

| Kaynak | Tanımlı ekran, kontrol, sınıf veya ana sözleşme |
|---|---|
| [analytics.ts](../../packages/client/src/analytics.ts) | `AnalyticsMetric`, `AnalyticsRule`, `AnalyticsConfig`, `MetricEvidence`, `MetricReceipt` |
| [freeText.ts](../../packages/client/src/freeText.ts) | `fitText`, `freeTextLines` |
| [index.ts](../../packages/client/src/index.ts) | `FloemApiError`, `HttpClient`, `DesktopSourceClient`, `DesktopClient`, `WebClient` |
| [paginated.ts](../../packages/client/src/paginated.ts) | `BandKind`, `ItemKind`, `PrintFormat`, `Condition`, `Calculation`, `PrintItem`, `PrintBand`, `PrintOrder`, `PrintGroup`, `PrintParameter`, `PagedReport`, `PagedLibrary`, `PrintOutput`, `PagedRunner`, `latestReports` |
| [printForms.ts](../../packages/client/src/printForms.ts) | `FormKind`, `detailLabels`, `DetailColumn`, `PrintTemplate`, `defaultPrintTemplate`, `PrintRecord`, `PrintChoices` |
| [printLayout.ts](../../packages/client/src/printLayout.ts) | `formWidthMm`, `mmToPt`, `bands`, `FormBand`, `LineShape`, `FormLine`, `RowText`, `RowPart`, `DetailBand`, `plainDetailBand`, `scaleLineX`, `FormColumn`, `FormTable`, `FormBlock`, `FreeText`, `formTitleBox`, `RowRule`, `PrintLayout`, `emptyPrintLayout`, `formTableColumns`, `groupFormLines`, `headerLabels`, `formCellText`, `formTableRows`, `formRowColor` |
| [scenarios.ts](../../packages/client/src/scenarios.ts) | `ScenarioParameter`, `ScenarioOutput`, `ScenarioDefinition`, `ScenarioQuery`, `ScenarioReceipt`, `ScenarioProposal`, `ScenarioScope`, `ScenarioProposalInput`, `ScenarioHistory`, `ScenarioWorkflow` |

## Python modülleri

| Katman | Uygulama dosyaları |
|---|---|
| `floem_bi` | [analytics_client.py](../../src/floem_bi/analytics_client.py), [analytics_demo.py](../../src/floem_bi/analytics_demo.py), [component_demo.py](../../src/floem_bi/component_demo.py), [demo_port.py](../../src/floem_bi/demo_port.py), [grid_demo.py](../../src/floem_bi/grid_demo.py), [inspector_demo.py](../../src/floem_bi/inspector_demo.py), [layout_demo.py](../../src/floem_bi/layout_demo.py), [pbip_compatibility.py](../../src/floem_bi/pbip_compatibility.py), [pbip_import.py](../../src/floem_bi/pbip_import.py), [powerbi_bookmarks.py](../../src/floem_bi/powerbi_bookmarks.py), [powerbi_layout.py](../../src/floem_bi/powerbi_layout.py), [powerbi_model.py](../../src/floem_bi/powerbi_model.py), [powerbi_open.py](../../src/floem_bi/powerbi_open.py), [powerbi_theme.py](../../src/floem_bi/powerbi_theme.py), [powerbi_worker.py](../../src/floem_bi/powerbi_worker.py), [process_demo.py](../../src/floem_bi/process_demo.py), [reconciliation.py](../../src/floem_bi/reconciliation.py), [runtime_demo.py](../../src/floem_bi/runtime_demo.py), [scenario_demo.py](../../src/floem_bi/scenario_demo.py), [semantic_demo.py](../../src/floem_bi/semantic_demo.py), [semantic_import.py](../../src/floem_bi/semantic_import.py), [semantic_validation.py](../../src/floem_bi/semantic_validation.py), [start_all.py](../../src/floem_bi/start_all.py) |
| `floem_bi/api` | [app.py](../../src/floem_bi/api/app.py) |
| `floem_bi/compiler` | [filters.py](../../src/floem_bi/compiler/filters.py), [ir.py](../../src/floem_bi/compiler/ir.py), [measures.py](../../src/floem_bi/compiler/measures.py), [sqlgen.py](../../src/floem_bi/compiler/sqlgen.py), [table_query.py](../../src/floem_bi/compiler/table_query.py), [timeintel.py](../../src/floem_bi/compiler/timeintel.py), [value_format.py](../../src/floem_bi/compiler/value_format.py) |
| `floem_bi/connectors` | [base.py](../../src/floem_bi/connectors/base.py), [hana.py](../../src/floem_bi/connectors/hana.py), [rest.py](../../src/floem_bi/connectors/rest.py), [sqlguard.py](../../src/floem_bi/connectors/sqlguard.py), [sqlite.py](../../src/floem_bi/connectors/sqlite.py), [sqlserver.py](../../src/floem_bi/connectors/sqlserver.py) |
| `floem_bi/dax` | [ast.py](../../src/floem_bi/dax/ast.py), [lexer.py](../../src/floem_bi/dax/lexer.py), [parser.py](../../src/floem_bi/dax/parser.py), [rename.py](../../src/floem_bi/dax/rename.py) |
| `floem_bi/demo` | [belge_raporu.py](../../src/floem_bi/demo/belge_raporu.py), [belge_sqlite.py](../../src/floem_bi/demo/belge_sqlite.py), [sapb1.py](../../src/floem_bi/demo/sapb1.py), [sayfali_rapor.py](../../src/floem_bi/demo/sayfali_rapor.py) |
| `floem_bi/desktop_service` | [__main__.py](../../src/floem_bi/desktop_service/__main__.py), [app.py](../../src/floem_bi/desktop_service/app.py), [component_library.py](../../src/floem_bi/desktop_service/component_library.py), [connections.py](../../src/floem_bi/desktop_service/connections.py), [publish.py](../../src/floem_bi/desktop_service/publish.py) |
| `floem_bi/document` | [document.py](../../src/floem_bi/document/document.py), [floemfile.py](../../src/floem_bi/document/floemfile.py), [jobs.py](../../src/floem_bi/document/jobs.py), [ops.py](../../src/floem_bi/document/ops.py), [print_forms.py](../../src/floem_bi/document/print_forms.py) |
| `floem_bi/engine` | [duckdb_engine.py](../../src/floem_bi/engine/duckdb_engine.py) |
| `floem_bi/gateway` | [__main__.py](../../src/floem_bi/gateway/__main__.py), [service_identity.py](../../src/floem_bi/gateway/service_identity.py) |
| `floem_bi/importer` | [loader.py](../../src/floem_bi/importer/loader.py), [relationships.py](../../src/floem_bi/importer/relationships.py), [types.py](../../src/floem_bi/importer/types.py) |
| `floem_bi/model` | [schema.py](../../src/floem_bi/model/schema.py), [semantic.py](../../src/floem_bi/model/semantic.py) |
| `floem_bi/paginated` | [font_widths.py](../../src/floem_bi/paginated/font_widths.py), [formula.py](../../src/floem_bi/paginated/formula.py), [latest_key.py](../../src/floem_bi/paginated/latest_key.py), [pagination.py](../../src/floem_bi/paginated/pagination.py), [render.py](../../src/floem_bi/paginated/render.py), [schema.py](../../src/floem_bi/paginated/schema.py), [service.py](../../src/floem_bi/paginated/service.py), [source.py](../../src/floem_bi/paginated/source.py), [word.py](../../src/floem_bi/paginated/word.py) |
| `floem_bi/report` | [analytics.py](../../src/floem_bi/report/analytics.py), [paging.py](../../src/floem_bi/report/paging.py), [query.py](../../src/floem_bi/report/query.py), [scenarios.py](../../src/floem_bi/report/scenarios.py), [schema.py](../../src/floem_bi/report/schema.py) |
| `floem_bi/server` | [__main__.py](../../src/floem_bi/server/__main__.py), [app.py](../../src/floem_bi/server/app.py), [auth.py](../../src/floem_bi/server/auth.py), [cloudflare_pilot.py](../../src/floem_bi/server/cloudflare_pilot.py), [db.py](../../src/floem_bi/server/db.py), [deployment.py](../../src/floem_bi/server/deployment.py), [document_refresh.py](../../src/floem_bi/server/document_refresh.py), [events.py](../../src/floem_bi/server/events.py), [mail.py](../../src/floem_bi/server/mail.py), [pilot.py](../../src/floem_bi/server/pilot.py), [pilot_config.py](../../src/floem_bi/server/pilot_config.py), [refresh.py](../../src/floem_bi/server/refresh.py), [scenario_workflow.py](../../src/floem_bi/server/scenario_workflow.py), [schedule.py](../../src/floem_bi/server/schedule.py) |
| `floem_bi/transform` | [engine.py](../../src/floem_bi/transform/engine.py), [steps.py](../../src/floem_bi/transform/steps.py) |

## HTTP ve WebSocket girişleri

Uçlar sunucudaki modül ve yöntem adına göre gruplandı. Aynı yolun GET, POST ve DELETE çalışmaları ayrı sayıldı. Bu liste, API anahtarları ve bağlantı parametreleri içermez.

| Uygulama | Rota grubu | Girişler |
|---|---|
| [Çekirdek geliştirme API](../../src/floem_bi/api/app.py) | compile | `POST /compile` |
| [Çekirdek geliştirme API](../../src/floem_bi/api/app.py) | dax | `POST /dax/validate` |
| [Çekirdek geliştirme API](../../src/floem_bi/api/app.py) | model | `GET /model` |
| [Çekirdek geliştirme API](../../src/floem_bi/api/app.py) | query | `POST /query` |
| [Desktop yerel servis](../../src/floem_bi/desktop_service/app.py) | connections | `POST /connections` · `GET /connections` · `DELETE /connections/{cid}` · `GET /connections/{cid}/databases` · `GET /connections/{cid}/objects` · `GET /connections/{cid}/columns` · `GET /connections/{cid}/preview` · `GET /connections/{cid}/foreign-keys` · `POST /connections/{cid}/sql` |
| [Desktop yerel servis](../../src/floem_bi/desktop_service/app.py) | document | `GET /document` · `POST /document/new` · `POST /document/open` · `POST /document/save` · `POST /document/ops` · `PUT /document/diagram` · `PUT /document/report` · `PUT /document/{document_id}/print-template` · `PUT /document/{document_id}/paginated` · `POST /document/{document_id}/paginated/run` · `GET /document/{document_id}/print-data/{kind}` · `POST /document/query` · `GET /document/tables/{table}/preview` · `POST /document/tables/{table}/rows` · `GET /document/tables/{table}/values` · `POST /document/transform/preview` · `POST /document/transform/apply` · `POST /document/{document_id}/transform/apply-batch` · `POST /document/dax/validate` · `POST /document/{document_id}/relationships/detect` · `POST /document/relationship-profile` · `POST /document/import` · `POST /document/refresh` · `POST /document/refresh/source` · `POST /document/{document_id}/table-source` |
| [Desktop yerel servis](../../src/floem_bi/desktop_service/app.py) | health | `GET /health` |
| [Desktop yerel servis](../../src/floem_bi/desktop_service/app.py) | jobs | `GET /jobs/{job_id}` · `POST /jobs/{job_id}/cancel` |
| [Desktop yerel servis](../../src/floem_bi/desktop_service/app.py) | library | `GET /library/components` · `PUT /library/components` |
| [Desktop yerel servis](../../src/floem_bi/desktop_service/app.py) | publish | `GET /publish/session` · `POST /publish/login` · `POST /publish/logout` · `GET /publish/workspaces` · `POST /publish/workspaces` · `GET /publish/gateways/{workspace_id}` · `POST /publish` |
| [Yayın API](../../src/floem_bi/server/app.py) | admin | `GET /api/admin/mail` · `PUT /api/admin/mail` · `POST /api/admin/mail/test` · `GET /api/admin/users` · `POST /api/admin/users` · `DELETE /api/admin/users/{uid}` · `POST /api/admin/users/grant` · `PUT /api/admin/users/{uid}/workspaces/{wid}` · `DELETE /api/admin/users/{uid}/workspaces/{wid}` · `PUT /api/admin/users/{uid}/admin` · `POST /api/admin/invitations/{iid}/resend` · `DELETE /api/admin/invitations/{iid}` |
| [Yayın API](../../src/floem_bi/server/app.py) | apps | `POST /api/apps/{aid}/access` · `DELETE /api/apps/{aid}/access/{uid}` · `DELETE /api/apps/{aid}/pending/{gid}` · `GET /api/apps` · `GET /api/apps/{aid}` · `GET /api/apps/{aid}/items/{iid}` · `POST /api/apps/{aid}/items/{iid}/query` · `POST /api/apps/{aid}/items/{iid}/paginated/run` |
| [Yayın API](../../src/floem_bi/server/app.py) | auth | `POST /api/auth/login` |
| [Yayın API](../../src/floem_bi/server/app.py) | datasets | `POST /api/datasets/{dsid}/gateway-sync` · `GET /api/datasets/{dsid}/source-bindings` · `PUT /api/datasets/{dsid}/source-bindings` · `POST /api/datasets/{dsid}/refresh` · `GET /api/datasets/{dsid}/schedule` · `PUT /api/datasets/{dsid}/schedule` · `GET /api/datasets/{dsid}/refreshes` · `GET /api/datasets/{dsid}` · `GET /api/datasets/{dsid}/security` · `POST /api/datasets/{dsid}/security/members` · `DELETE /api/datasets/{dsid}/security/members/{mid}` |
| [Yayın API](../../src/floem_bi/server/app.py) | events | `POST /api/events/ticket` · `GET /api/events` |
| [Yayın API](../../src/floem_bi/server/app.py) | gateway-sources | `POST /api/gateway-sources` |
| [Yayın API](../../src/floem_bi/server/app.py) | gateways | `POST /api/gateways` · `POST /api/gateways/register` · `WEBSOCKET /api/gateways/connect/{gateway_id}` |
| [Yayın API](../../src/floem_bi/server/app.py) | health | `GET /api/health` |
| [Yayın API](../../src/floem_bi/server/app.py) | invitations | `GET /api/invitations/{token}` · `POST /api/invitations/{token}/accept` |
| [Yayın API](../../src/floem_bi/server/app.py) | mail | `GET /api/mail/inbox` · `GET /api/mail/inbox/{mid}` |
| [Yayın API](../../src/floem_bi/server/app.py) | me | `GET /api/me` |
| [Yayın API](../../src/floem_bi/server/app.py) | reports | `GET /api/reports/{rid}` · `POST /api/reports/{rid}/query` · `POST /api/reports/{rid}/paginated/run` · `GET /api/reports/{rid}/access` · `POST /api/reports/{rid}/share` · `DELETE /api/reports/{rid}/share/{uid}` · `DELETE /api/reports/{rid}/pending/{gid}` |
| [Yayın API](../../src/floem_bi/server/app.py) | shared-with-me | `GET /api/shared-with-me` |
| [Yayın API](../../src/floem_bi/server/app.py) | workspaces | `GET /api/workspaces/{wid}/gateways` · `GET /api/workspaces/{wid}/gateway-sources` · `GET /api/workspaces/{wid}/source-status` · `GET /api/workspaces` · `POST /api/workspaces` · `DELETE /api/workspaces/{wid}` · `GET /api/workspaces/{wid}/content` · `POST /api/workspaces/{wid}/publish` · `GET /api/workspaces/{wid}/app` · `PUT /api/workspaces/{wid}/app` · `DELETE /api/workspaces/{wid}/app` |
| [Yayın API](../../src/floem_bi/server/app.py) | {path:path} | `GET /{path:path}` |
| [Yayın senaryo iş akışı](../../src/floem_bi/server/scenario_workflow.py) | Rapor önerileri | `POST /api/reports/{rid}/scenario-proposals` · `POST /api/reports/{rid}/scenario-proposals/history` · `POST /api/reports/{rid}/scenario-proposals/{proposal_id}/decision` |
| [Yayın senaryo iş akışı](../../src/floem_bi/server/scenario_workflow.py) | App öğesi önerileri | `POST /api/apps/{aid}/items/{iid}/scenario-proposals` · `POST /api/apps/{aid}/items/{iid}/scenario-proposals/history` · `POST /api/apps/{aid}/items/{iid}/scenario-proposals/{proposal_id}/decision` |

## Ana süreç, kurulum ve işletim

| Dizin | Kaynaklar |
|---|---|
| `apps/desktop/electron` | [main.cjs](../../apps/desktop/electron/main.cjs), [preload.cjs](../../apps/desktop/electron/preload.cjs) |
| `apps/desktop/scripts` | [dev.mjs](../../apps/desktop/scripts/dev.mjs) |
| `deploy` | [build-windows-server.py](../../deploy/build-windows-server.py), [docker-compose.yml](../../deploy/docker-compose.yml), [Dockerfile](../../deploy/Dockerfile), [mail-dev.yml](../../deploy/mail-dev.yml), [maintenance.py](../../deploy/maintenance.py), [windows_server.py](../../deploy/windows_server.py), [windows_transfer.py](../../deploy/windows_transfer.py) |
| `packaging` | [build-floemway.ps1](../../packaging/build-floemway.ps1), [build-service.mjs](../../packaging/build-service.mjs), [floem-service.spec](../../packaging/floem-service.spec), [floem_service_entry.py](../../packaging/floem_service_entry.py), [floemway.nsi](../../packaging/floemway.nsi), [floemway.spec](../../packaging/floemway.spec), [floemway_entry.py](../../packaging/floemway_entry.py), [FloemwayService.cs](../../packaging/FloemwayService.cs), [run-server.mjs](../../packaging/run-server.mjs), [service-setup.ps1](../../packaging/service-setup.ps1) |
| `scripts` | [benchmark-import.py](../../scripts/benchmark-import.py), [benchmark-report.py](../../scripts/benchmark-report.py), [create-responsive-demo.mjs](../../scripts/create-responsive-demo.mjs) |

Kapsamda 137 TypeScript/TSX modülü, paket başlatıcıları dahil 109 Python modülü ve 120 yöntem/yol girişi var. Stil dosyaları, ürün görselleri ve fontlar ilgili bileşenle birlikte kullanılır. `research` tasarım araştırmalarını, `examples` örnek modelleri, `tests` doğrulama araçlarını, `build` üretilmiş çıktıları içerir.

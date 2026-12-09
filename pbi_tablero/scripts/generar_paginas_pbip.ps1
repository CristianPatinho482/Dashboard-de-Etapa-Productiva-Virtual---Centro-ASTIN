$ErrorActionPreference = 'Stop'

$reportPath = Join-Path $PSScriptRoot '..\Tablero_Auditoria_EP.Report'
$reportPath = [System.IO.Path]::GetFullPath($reportPath)
$definitionPath = Join-Path $reportPath 'definition'
$pagesPath = Join-Path $definitionPath 'pages'

$schemaRoot = 'https://developer.microsoft.com/json-schemas/fabric/item/report/definition'
$schemas = @{
    Version = "$schemaRoot/versionMetadata/1.0.0/schema.json"
    Report = "$schemaRoot/report/3.2.0/schema.json"
    Pages = "$schemaRoot/pagesMetadata/1.1.0/schema.json"
    Page = "$schemaRoot/page/2.1.0/schema.json"
    Visual = "$schemaRoot/visualContainer/2.7.0/schema.json"
}

function Get-StableId([string] $seed) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [System.Text.Encoding]::UTF8.GetBytes($seed)
        $hash = $sha.ComputeHash($bytes)
        return ([System.Convert]::ToHexString($hash).ToLowerInvariant()).Substring(0, 20)
    } finally {
        $sha.Dispose()
    }
}

function Write-JsonFile([string] $path, $value) {
    $parent = Split-Path -Parent $path
    New-Item -ItemType Directory -Path $parent -Force | Out-Null
    $json = ConvertTo-Json -InputObject $value -Depth 100
    [System.IO.File]::WriteAllText($path, $json, [System.Text.UTF8Encoding]::new($false))
}

function New-Literal([string] $value) {
    return @{ expr = @{ Literal = @{ Value = $value } } }
}

function New-Color([string] $hex) {
    return @{ solid = @{ color = (New-Literal "'$hex'") } }
}

function New-Projection([string] $table, [string] $property, [bool] $measure = $false, [string] $label = '') {
    if ([string]::IsNullOrWhiteSpace($label)) { $label = $property }
    $kind = if ($measure) { 'Measure' } else { 'Column' }
    return @{
        field = @{ $kind = @{ Expression = @{ SourceRef = @{ Entity = $table } }; Property = $property } }
        queryRef = "$table.$property"
        nativeQueryRef = $property
        displayName = $label
    }
}

function New-VisualTitle([string] $title) {
    return @{
        title = @(@{ properties = @{ show = (New-Literal 'true'); text = (New-Literal "'$title'") } })
    }
}

function New-BasePosition([double] $x, [double] $y, [double] $width, [double] $height, [int] $order) {
    return [ordered]@{ x = $x; y = $y; z = $order * 1000; height = $height; width = $width; tabOrder = $order }
}

function Add-Visual([string] $pageId, [string] $key, $position, $visual) {
    $visualId = Get-StableId "visual:${pageId}:$key"
    $container = [ordered]@{
        '$schema' = $schemas.Visual
        name = $visualId
        position = $position
        visual = $visual
    }
    $visualFolder = Join-Path (Join-Path (Join-Path $pagesPath $pageId) 'visuals') $visualId
    Write-JsonFile (Join-Path $visualFolder 'visual.json') $container
}

function New-Card([string] $measure, [string] $caption, [string] $key, [string] $pageId, [double] $x, [double] $y, [double] $width, [double] $height, [int] $order, [string] $valueColor = '#00304D', [int] $valueFontSize = 30) {
    $projection = New-Projection '_Medidas_Auditoria' $measure $true $caption
    $visual = @{
        visualType = 'cardVisual'
        query = @{ queryState = @{ Data = @{ projections = @($projection) } } }
        objects = @{
            value = @(@{ properties = @{ fontSize = (New-Literal "${valueFontSize}D"); fontColor = (New-Color $valueColor) }; selector = @{ id = 'default' } })
            label = @(@{ properties = @{ fontSize = (New-Literal '10D'); fontColor = (New-Color '#536773') }; selector = @{ id = 'default' } })
            padding = @(@{ properties = @{ paddingUniform = (New-Literal '8D') }; selector = @{ id = 'default' } })
            layout = @(@{ properties = @{ paddingUniform = (New-Literal '0D') }; selector = @{ id = 'default' } })
        }
        visualContainerObjects = @{
            background = @(@{ properties = @{ show = (New-Literal 'true'); color = (New-Color '#FFFFFF'); transparency = (New-Literal '0D') } })
            border = @(@{ properties = @{ show = (New-Literal 'true'); color = (New-Color '#DCE3E6'); width = (New-Literal '1D'); radius = (New-Literal '5D') } })
        }
        drillFilterOtherVisuals = $true
    }
    Add-Visual $pageId $key (New-BasePosition $x $y $width $height $order) $visual
}

function New-Slicer([string] $table, [string] $column, [string] $caption, [string] $key, [string] $pageId, [double] $x, [double] $y, [double] $width, [double] $height, [int] $order) {
    $projection = New-Projection $table $column $false $caption
    $visual = @{
        visualType = 'slicer'
        query = @{ queryState = @{ Values = @{ projections = @($projection) } } }
        objects = @{ data = @(@{ properties = @{ mode = (New-Literal "'Dropdown'") } }) }
        visualContainerObjects = (New-VisualTitle $caption)
        drillFilterOtherVisuals = $true
    }
    Add-Visual $pageId $key (New-BasePosition $x $y $width $height $order) $visual
}

function New-TextBox([string] $pageId, [string] $key, [string] $text, [string] $subtitle, [double] $x, [double] $y, [double] $width, [double] $height, [int] $order, [string] $background = '', [bool] $bold = $false) {
    $runs = @(@{ value = $text; textStyle = @{ fontFamily = 'Segoe UI Semibold'; fontSize = '24px'; color = '#FFFFFF'; bold = $true } })
    $paragraphs = @(@{ textRuns = $runs; horizontalTextAlignment = 'left' })
    if (-not [string]::IsNullOrWhiteSpace($subtitle)) {
        $paragraphs += @{ textRuns = @(@{ value = $subtitle; textStyle = @{ fontFamily = 'Segoe UI'; fontSize = '12px'; color = '#D8E7EC' } }); horizontalTextAlignment = 'left' }
    }
    $visual = @{
        visualType = 'textbox'
        objects = @{ general = @(@{ properties = @{ paragraphs = $paragraphs } }) }
        visualContainerObjects = @{
            title = @(@{ properties = @{ show = (New-Literal 'false') } })
            border = @(@{ properties = @{ show = (New-Literal 'false') } })
            padding = @(@{ properties = @{ top = (New-Literal '0D'); bottom = (New-Literal '0D'); left = (New-Literal '0D'); right = (New-Literal '0D') } })
        }
        drillFilterOtherVisuals = $true
    }
    if (-not [string]::IsNullOrWhiteSpace($background)) {
        $visual.visualContainerObjects.background = @(@{ properties = @{ show = (New-Literal 'true'); color = (New-Color $background); transparency = (New-Literal '0D') } })
    } else {
        $visual.visualContainerObjects.background = @(@{ properties = @{ show = (New-Literal 'false') } })
    }
    Add-Visual $pageId $key (New-BasePosition $x $y $width $height $order) $visual
}

function New-Logo([string] $pageId, [string] $key, [double] $x, [double] $y, [double] $width, [double] $height, [int] $order) {
    $logoName = 'IsotipoSENA_ASTIN_20261204.png'
    $visual = @{
        visualType = 'image'
        objects = @{
            general = @(@{ properties = @{} })
            image = @(@{ properties = @{ sourceFile = @{ image = @{
                name = (New-Literal "'$logoName'")
                url = @{ expr = @{ ResourcePackageItem = @{ PackageName = 'RegisteredResources'; PackageType = 1; ItemName = $logoName } } }
                scaling = (New-Literal "'Fit'")
            } } } })
        }
        visualContainerObjects = @{
            title = @(@{ properties = @{ show = (New-Literal 'false') } })
            background = @(@{ properties = @{ show = (New-Literal 'false') } })
            border = @(@{ properties = @{ show = (New-Literal 'false') } })
        }
        drillFilterOtherVisuals = $true
    }
    Add-Visual $pageId $key (New-BasePosition $x $y $width $height $order) $visual
}

function New-Chart([string] $pageId, [string] $key, [string] $visualType, [string] $title, [hashtable] $queryState, [double] $x, [double] $y, [double] $width, [double] $height, [int] $order) {
    $visual = @{
        visualType = $visualType
        query = @{ queryState = $queryState }
        visualContainerObjects = (New-VisualTitle $title)
        drillFilterOtherVisuals = $true
    }
    if ($visualType -in @('barChart','clusteredBarChart','columnChart','clusteredColumnChart')) {
        $visual.objects = @{ labels = @(@{ properties = @{ show = (New-Literal 'true') } }) }
    }
    Add-Visual $pageId $key (New-BasePosition $x $y $width $height $order) $visual
}

function New-Table([string] $pageId, [string] $key, [array] $columns, [string] $title, [double] $x, [double] $y, [double] $width, [double] $height, [int] $order) {
    $projections = @()
    $columnWidths = @()
    foreach ($column in $columns) {
        $projection = New-Projection $column.Table $column.Property $false $column.Label
        $projections += $projection
        if ($column.Width) {
            $columnWidths += @{
                properties = @{ value = (New-Literal "$($column.Width)D") }
                selector = @{ metadata = $projection.queryRef }
            }
        }
    }
    $visual = @{
        visualType = 'tableEx'
        query = @{ queryState = @{ Values = @{ projections = $projections } } }
        objects = @{
            columnHeaders = @(@{ properties = @{
                autoSizeColumnWidth = (New-Literal 'false')
                columnAdjustment = (New-Literal "'fixedWidth'")
            } })
            columnWidth = $columnWidths
        }
        visualContainerObjects = (New-VisualTitle $title)
        drillFilterOtherVisuals = $true
    }
    Add-Visual $pageId $key (New-BasePosition $x $y $width $height $order) $visual
}

if (-not (Test-Path -LiteralPath $reportPath)) { throw "No existe la carpeta del informe: $reportPath" }

# El formato PBIR y el archivo heredado report.json son excluyentes.
$legacyFile = Join-Path $reportPath 'report.json'
if (Test-Path -LiteralPath $legacyFile) {
    $legacyBackup = Join-Path (Split-Path -Parent $reportPath) 'Tablero_Auditoria_EP.Report.legacy-empty.json'
    Move-Item -LiteralPath $legacyFile -Destination $legacyBackup -Force
}
if (Test-Path -LiteralPath $definitionPath) {
    Remove-Item -LiteralPath $definitionPath -Recurse -Force
}
New-Item -ItemType Directory -Path $pagesPath -Force | Out-Null

$pageResumen = Get-StableId 'page:resumen_ejecutivo'
$pageDetalle = Get-StableId 'page:seguimiento_por_aprendiz'

Write-JsonFile (Join-Path $definitionPath 'version.json') ([ordered]@{
    '$schema' = $schemas.Version
    version = '2.0.0'
})

$themeName = 'SENA_ASTIN_2026'
Write-JsonFile (Join-Path $definitionPath 'report.json') ([ordered]@{
    '$schema' = $schemas.Report
    themeCollection = @{
        customTheme = @{
            name = "$themeName.json"
            reportVersionAtImport = @{ visual = '2.7.0'; report = '3.2.0'; page = '2.1.0' }
            type = 'RegisteredResources'
        }
    }
    resourcePackages = @(@{
        name = 'RegisteredResources'
        type = 'RegisteredResources'
        items = @(
            @{ name = "$themeName.json"; path = "$themeName.json"; type = 'CustomTheme' },
            @{ name = 'IsotipoSENA_ASTIN_20261204.png'; path = 'IsotipoSENA_ASTIN_20261204.png'; type = 'Image' }
        )
    })
    settings = @{
        useStylableVisualContainerHeader = $true
        defaultFilterActionIsDataFilter = $true
        defaultDrillFilterOtherVisuals = $true
        allowChangeFilterTypes = $true
        allowInlineExploration = $true
        useEnhancedTooltips = $true
    }
})

Write-JsonFile (Join-Path $pagesPath 'pages.json') ([ordered]@{
    '$schema' = $schemas.Pages
    pageOrder = @($pageResumen, $pageDetalle)
    activePageName = $pageResumen
})

foreach ($page in @(
    @{ Id = $pageResumen; Name = 'Resumen ejecutivo' },
    @{ Id = $pageDetalle; Name = 'Seguimiento por aprendiz' }
)) {
    $pageDir = Join-Path $pagesPath $page.Id
    New-Item -ItemType Directory -Path (Join-Path $pageDir 'visuals') -Force | Out-Null
    Write-JsonFile (Join-Path $pageDir 'page.json') ([ordered]@{
        '$schema' = $schemas.Page
        name = $page.Id
        displayName = $page.Name
        displayOption = 'FitToPage'
        height = 900
        width = 1600
    })
}

# Página 1: resumen de cumplimiento, hallazgos y filtros interactivos.
New-TextBox $pageResumen 'header' 'AUDITORÍA DOCUMENTAL' 'ETAPA PRODUCTIVA  |  CENTRO ASTIN · SENA' 104 16 1050 64 1 '#00304D'
New-Logo $pageResumen 'logo' 28 20 56 56 2
New-Card 'Texto_Ultimo_Escaneo' 'Último escaneo' 'scan' $pageResumen 1270 22 286 54 3 '#00304D' 18

$kpisResumen = @(
    @{ Measure = 'Total_Aprendices_EP'; Label = 'Aprendices en EP'; Key = 'kpi_total' },
    @{ Measure = 'Porc_Cumplimiento_Documental'; Label = '% cumplimiento'; Key = 'kpi_cumplimiento' },
    @{ Measure = 'Aprendices_Al_Dia'; Label = 'Al día'; Key = 'kpi_al_dia' },
    @{ Measure = 'Aprendices_Incompletos'; Label = 'Incompletos'; Key = 'kpi_incompletos' },
    @{ Measure = 'Aprendices_Criticos'; Label = 'Críticos / rechazados'; Key = 'kpi_criticos' }
)
$kpiXs = @(32, 341, 650, 959, 1268)
$kpiColors = @('#697780', '#39A900', '#007832', '#B98200', '#B3261E')
for ($i = 0; $i -lt $kpisResumen.Count; $i++) {
    $item = $kpisResumen[$i]
    New-Card $item.Measure $item.Label $item.Key $pageResumen $kpiXs[$i] 112 300 92 (4 + $i) $kpiColors[$i]
}

$slicers = @(
    @{ Table = 'Dim_Programa_Ficha'; Column = 'PROGRAMA_FORMACION'; Label = 'Programa de formación'; Key = 'programa' },
    @{ Table = 'Dim_Programa_Ficha'; Column = 'FICHA'; Label = 'Ficha'; Key = 'ficha' },
    @{ Table = 'Dim_Estado_Auditoria'; Column = 'ESTADO_GLOBAL'; Label = 'Estado documental'; Key = 'estado' },
    @{ Table = 'Dim_Instructor_Seguimiento'; Column = 'INSTRUCTOR'; Label = 'Instructor de seguimiento'; Key = 'instructor' }
)
$slicerXs = @(32, 423, 814, 1205)
for ($i = 0; $i -lt $slicers.Count; $i++) {
    $item = $slicers[$i]
    New-Slicer $item.Table $item.Column $item.Label "slicer_$($item.Key)" $pageResumen $slicerXs[$i] 220 363 78 (10 + $i)
}

$byFichaState = @{
    Category = @{ projections = @((New-Projection 'Dim_Programa_Ficha' 'PROGRAMA_FORMACION' $false 'Programa de formación')) }
    Y = @{ projections = @(
        (New-Projection '_Medidas_Auditoria' 'Aprendices_Al_Dia' $true 'Al día'),
        (New-Projection '_Medidas_Auditoria' 'Aprendices_Incompletos' $true 'Incompletos'),
        (New-Projection '_Medidas_Auditoria' 'Aprendices_Criticos' $true 'Rechazados')
    ) }
}
New-Chart $pageResumen 'cumplimiento_ficha' 'clusteredBarChart' 'Cumplimiento por programa · filtra por ficha' $byFichaState 32 320 930 538 20

$stateDistribution = @{
    Category = @{ projections = @((New-Projection 'Dim_Estado_Auditoria' 'ESTADO_GLOBAL' $false 'Estado documental')) }
    Y = @{ projections = @((New-Projection '_Medidas_Auditoria' 'Total_Aprendices_EP' $true 'Aprendices')) }
}
New-Chart $pageResumen 'distribucion_estado' 'donutChart' 'Distribución por estado documental' $stateDistribution 980 320 588 246 21

$causes = @{
    Category = @{ projections = @((New-Projection 'Dim_Causa_Hallazgo' 'Causa' $false 'Causa de retraso')) }
    Y = @{ projections = @((New-Projection '_Medidas_Auditoria' 'Casos_por_Hallazgo' $true 'Casos')) }
}
New-Chart $pageResumen 'hallazgos' 'barChart' 'Principales hallazgos documentales' $causes 980 582 588 276 22

# Página 2: alertas accionables y tabla de detalle con recomendaciones por aprendiz.
New-TextBox $pageDetalle 'header' 'SEGUIMIENTO POR APRENDIZ' 'REQUISITOS, ALERTAS Y RECOMENDACIONES AUTOMÁTICAS' 104 16 1050 64 1 '#00304D'
New-Logo $pageDetalle 'logo' 28 20 56 56 2
New-Card 'Texto_Ultimo_Escaneo' 'Último escaneo' 'scan' $pageDetalle 1270 22 286 54 3 '#00304D' 18

$kpisAlerta = @(
    @{ Measure = 'Casos_Falta_Firma_Instructor'; Label = 'Falta firma F-023'; Key = 'firma' },
    @{ Measure = 'Casos_Alerta_ARL'; Label = 'Alertas ARL'; Key = 'arl' },
    @{ Measure = 'Total_Bitacoras_Pendientes'; Label = 'Bitácoras pendientes'; Key = 'bitacoras' },
    @{ Measure = 'Aprendices_Pendientes_Auditoria'; Label = 'Pendientes de auditoría'; Key = 'pendientes' }
)
$alertXs = @(32, 423, 814, 1205)
$alertColors = @('#B3261E', '#B3261E', '#B98200', '#00304D')
for ($i = 0; $i -lt $kpisAlerta.Count; $i++) {
    $item = $kpisAlerta[$i]
    New-Card $item.Measure $item.Label "kpi_$($item.Key)" $pageDetalle $alertXs[$i] 112 363 92 (4 + $i) $alertColors[$i]
}

for ($i = 0; $i -lt $slicers.Count; $i++) {
    $item = $slicers[$i]
    New-Slicer $item.Table $item.Column $item.Label "slicer_$($item.Key)" $pageDetalle $slicerXs[$i] 220 363 78 (10 + $i)
}

$detailColumns = @(
    @{ Table = 'Fact_Auditoria_Aprendices'; Property = 'NUMERO_IDENTIFICACION'; Label = 'Documento'; Width = 100 },
    @{ Table = 'Fact_Auditoria_Aprendices'; Property = 'NOMBRE_COMPLETO'; Label = 'Aprendiz'; Width = 150 },
    @{ Table = 'Fact_Auditoria_Aprendices'; Property = 'FICHA'; Label = 'Ficha'; Width = 70 },
    @{ Table = 'Fact_Auditoria_Aprendices'; Property = 'ALTERNATIVA_SELECCIONADA'; Label = 'Alternativa'; Width = 140 },
    @{ Table = 'Fact_Auditoria_Aprendices'; Property = 'BITACORAS_CARGADAS'; Label = 'Bitácoras cargadas'; Width = 160 },
    @{ Table = 'Fact_Auditoria_Aprendices'; Property = 'BITACORAS_FALTANTES'; Label = 'Bitácoras faltantes'; Width = 160 },
    @{ Table = 'Fact_Auditoria_Aprendices'; Property = 'FIRMA_INSTRUCTOR_F023'; Label = 'Firma F-023'; Width = 120 },
    @{ Table = 'Fact_Auditoria_Aprendices'; Property = 'ARL_ESTADO'; Label = 'ARL'; Width = 75 },
    @{ Table = 'Fact_Auditoria_Aprendices'; Property = 'ESTADO_GLOBAL'; Label = 'Estado global'; Width = 135 },
    @{ Table = 'Fact_Auditoria_Aprendices'; Property = 'OBSERVACIONES_RECOMENDACIONES'; Label = 'Observaciones / recomendaciones'; Width = 420 }
)
New-Table $pageDetalle 'detalle_aprendices' $detailColumns 'Expedientes y recomendaciones por aprendiz' 32 320 1536 538 20

Write-Host "Diseño PBIR creado en: $reportPath"
Write-Host "Páginas: Resumen ejecutivo; Seguimiento por aprendiz"

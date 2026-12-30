<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>
<qgis hasScaleBasedVisibilityFlag="1" labelsEnabled="1" layerType="Vector" maxScale="0" minScale="25000" styleCategories="Symbology|Labeling|Rendering" version="4.4.0-Auckland">
  <renderer-v2 type="singleSymbol" symbollevels="0" enableorderby="0" forceraster="0">
    <symbols>
      <symbol type="line" name="0" alpha="1" clip_to_extent="1" force_rhr="0">
        <layer class="SimpleLine" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="line_color" type="QString" value="71,255,0,255"/>
            <Option name="line_style" type="QString" value="solid"/>
            <Option name="line_width" type="QString" value="0.65"/>
            <Option name="line_width_unit" type="QString" value="MM"/>
            <Option name="capstyle" type="QString" value="round"/>
            <Option name="joinstyle" type="QString" value="round"/>
          </Option>
        </layer>
      </symbol>
    </symbols>
  </renderer-v2>
  <labeling type="simple">
    <settings calloutType="simple">
      <text-style fieldName="coalesce(&quot;Etichetta&quot;, format_number(&quot;Dist_Ult&quot;, 3) || ' m')" isExpression="1" fontFamily="Segoe UI" fontSize="7.5" fontSizeUnit="Point" fontWeight="700" textColor="15,23,42,255" textOpacity="1" textOrientation="horizontal" multilineHeight="1.15">
        <text-buffer bufferDraw="0" bufferSize="0.6" bufferSizeUnits="MM" bufferColor="255,255,255,255" bufferOpacity="1"/>
        <background shapeDraw="1" shapeType="0" shapeSizeType="0" shapeSizeX="1.6" shapeSizeY="1.0" shapeSizeUnit="MM" shapeOffsetX="0" shapeOffsetY="0" shapeOffsetUnit="MM" shapeRadiiX="3" shapeRadiiY="3" shapeRadiiUnit="Point" shapeFillColor="255,255,255,215" shapeBorderColor="34,197,94,255" shapeBorderWidth="0.35" shapeBorderWidthUnit="MM" shapeOpacity="1" shapeJoinStyle="64"/>
      </text-style>
      <text-format multilineAlign="1" decimals="3" formatNumbers="0"/>
      <placement placement="1" quadOffset="4" xOffset="0" yOffset="0" offsetUnits="MM" geometryGenerator="line_interpolate_point($geometry, $length / 2.0)" geometryGeneratorEnabled="1" geometryGeneratorType="PointGeometry" layerType="LineGeometry" priority="6" overlapHandling="AllowOverlapIfRequired"/>
      <rendering drawLabels="1" scaleVisibility="1" scaleMin="1" scaleMax="12000" obstacle="0" mergeLines="0" fontMinPixelSize="3" fontMaxPixelSize="10000"/>
    </settings>
  </labeling>
</qgis>

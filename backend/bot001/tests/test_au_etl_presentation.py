from pathlib import Path
import sys

BOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BOT / "etl"))

from etl.price_policy_fact_au import parse_pbs_xml  # noqa: E402


def test_parse_pbs_xml_preserves_tpuu_presentation_and_pricing_content(tmp_path):
    xml = tmp_path / "pbs.xml"
    xml.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<schedule
  xmlns:xml="http://www.w3.org/XML/1998/namespace"
  xmlns:xlink="http://www.w3.org/1999/xlink"
  xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <organisations-list>
    <organisation xml:id="org1"><title>Merck Sharp &amp; Dohme (Australia) Pty Ltd</title></organisation>
  </organisations-list>
  <drugs-list>
    <tpuu xml:id="tpuu-keytruda">
      <preferred-term rdf:resource="http://pbs.gov.au/clinical">Keytruda 100 mg/4 mL injection, 4 mL vial</preferred-term>
      <content rdf:resource="http://pbs.gov.au/reference/unit-of-measure/mg">100</content>
      <brand-name><value>Keytruda</value></brand-name>
      <organisation-reference xlink:href="#org1"/>
    </tpuu>
  </drugs-list>
    <program>
    <code>GE</code>
    <prescribing-rule xml:id="rule1">
      <prescribing-text-references-list>
        <administrative-advice-reference>
          <code rdf:resource="http://pbs.gov.au/code/restriction">25071</code>
        </administrative-advice-reference>
      </prescribing-text-references-list>
      <infusible>
        <preferred-term>pembrolizumab</preferred-term>
        <code rdf:resource="http://pbs.gov.au/code/item">12130K</code>
        <ATC rdf:resource="http://www.whocc.no/ATC#L01FF02">
          <code rdf:resource="http://www.whocc.no/ATC#">L01FF02</code>
        </ATC>
        <product-listing xml:id="pl1">
          <tpuu-reference xlink:href="#tpuu-keytruda"/>
          <reimbursement>
            <ex-manufacturer><amount>3823.75</amount></ex-manufacturer>
            <content rdf:resource="http://pbs.gov.au/reference/unit-of-measure/mg">100</content>
          </reimbursement>
          <manufacturer>
            <content rdf:resource="http://pbs.gov.au/reference/unit-of-measure/mg">100</content>
          </manufacturer>
        </product-listing>
        <maximum-prescribable rdf:resource="http://pbs.gov.au/reference/unit-of-measure/mg">
          <value>200</value>
        </maximum-prescribable>
        <number-repeats><value>3</value></number-repeats>
      </infusible>
    </prescribing-rule>
  </program>
</schedule>
""",
        encoding="utf-8",
    )

    rows = parse_pbs_xml(str(xml), 2026, 2)

    assert len(rows) == 1
    row = rows[0]
    assert row["AU_Item_Code"] == "12130K"
    assert row["AU_Brand_Name"] == "Keytruda 100 mg/4 mL injection, 4 mL vial"
    assert row["original_drug_name"] == "Keytruda 100 mg/4 mL injection, 4 mL vial"
    assert row["AU_Presentation_Name"] == "Keytruda 100 mg/4 mL injection, 4 mL vial"
    assert row["AU_Presentation_Strength_Value"] == "100"
    assert row["AU_Presentation_Strength_Unit"] == "mg"
    assert row["AU_Pricing_Content_Value"] == "100"
    assert row["AU_Pricing_Content_Unit"] == "mg"
    assert row["AU_Presentation_Source"] == "AU_PBS_TPUU_REFERENCE"

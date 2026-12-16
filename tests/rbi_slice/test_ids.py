from opspilot.common.ids import dept_doc_id, npci_doc_id, rbi_doc_id


def test_rbi_doc_id():
    assert rbi_doc_id("RBI/2025-26/101") == "rbi_2025-26_101"
    assert rbi_doc_id("RBI/2025-26/100") == "rbi_2025-26_100"


def test_npci_doc_id():
    assert npci_doc_id("141") == "npci_upi_oc_141"
    assert npci_doc_id("141", "B") == "npci_upi_oc_141b"
    assert npci_doc_id("107", "A") == "npci_upi_oc_107a"


def test_dept_doc_id():
    assert dept_doc_id("DBR.AML.BC.No.81/14.01.001/2015-16") == "rbi_dbr-aml-bc-no-81-14-01-001-2015-16"


def test_rbi_doc_id_with_department_prefix():
    # Department-prefixed serials run their own sequence, so keep the department in the id.
    assert rbi_doc_id("RBI/DPSS/2025-26/141") == "rbi_dpss_2025-26_141"

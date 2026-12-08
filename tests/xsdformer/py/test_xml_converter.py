import binascii
import os
import subprocess
import sys
import types
import xml.etree.ElementTree as ET

import pytest
from google.protobuf import text_format
from lxml import etree

from tests.xsdformer import conftest
from xsdformer.xsd import xsd


def test_book_role_converter(
    book_converter: types.ModuleType,
) -> None:
    book_pb2 = book_converter.book_pb2
    assert hasattr(book_converter, 'Role')
    assert book_converter.Role('editor') == book_pb2.Role.ROLE_EDITOR


_BOOK_XML = """
<book id="bk101" status="new">
  <authors>
    <author>
      <name>Gambardella, Matthew</name>
      <role>author</role>
    </author>
  </authors>
  <title>XML Developer's Guide</title>
  <isbn>0-07-212679-9</isbn>
  <metadata>
    <extra>
        <some_tag>some value</some_tag>
    </extra>
  </metadata>
</book>
"""

_BOOK_PROTO = """
id: "bk101"
status: STATUS_NEW
authors {
  author {
    name: "Gambardella, Matthew"
    role: ROLE_AUTHOR
  }
}
title: "XML Developer's Guide"
isbn: "0-07-212679-9"
"""


def test_xml_to_proto(
    book_converter: types.ModuleType,
) -> None:
    root = etree.XML(_BOOK_XML, parser=None)
    proto_book = book_converter.Book(root)

    metadata_el = root.find('metadata')
    assert metadata_el is not None
    expected_metadata = etree.tostring(metadata_el).decode('utf-8')
    assert proto_book.metadata == expected_metadata
    proto_book.ClearField('metadata')
    book_pb2 = book_converter.book_pb2
    expected_book = text_format.Parse(_BOOK_PROTO, book_pb2.Book())

    assert proto_book == expected_book


def test_xml_to_proto_stdlib_parser(
    book_converter: types.ModuleType,
) -> None:
    # The generated converter is parser-agnostic: a stdlib (or defusedxml)
    # element drives it identically to an lxml one, including the
    # _xml_as_str/tostring path exercised by the COMPLEXANY `metadata` field.
    root = ET.fromstring(_BOOK_XML)  # noqa: S314 — trusted literal test data
    proto_book = book_converter.Book(root)

    metadata_el = root.find('metadata')
    assert metadata_el is not None
    expected_metadata = ET.tostring(metadata_el, encoding='unicode')
    assert proto_book.metadata == expected_metadata
    proto_book.ClearField('metadata')
    book_pb2 = book_converter.book_pb2
    expected_book = text_format.Parse(_BOOK_PROTO, book_pb2.Book())

    assert proto_book == expected_book


_UNION_XSD = """
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">

  <xs:simpleType name="IntOrString">
    <xs:union memberTypes="xs:int xs:string"/>
  </xs:simpleType>

  <xs:element name="root">
    <xs:complexType>
      <xs:sequence>
        <xs:element name="value" type="IntOrString"/>
      </xs:sequence>
    </xs:complexType>
  </xs:element>

</xs:schema>
"""


def test_xsd_union(
    py_converter_module_factory: conftest.PyConverterModuleFactory,
) -> None:
    # TODO: should unions of different atomic types be represented as protobuf oneof?
    #   pro:
    #     * more accurately reflects the original data.
    #     * more compact representation.
    #     * better typesafety.
    #   con:
    #     * more awkward to access. value_int / value_string - need to know which
    #       one.
    #     * have to synthesize field name suffixes.
    union_module = py_converter_module_factory(
        _UNION_XSD,
        proto_namespace='union',
        py_module='union',
    )
    union_pb2 = union_module.union_pb2
    # Test with an integer value
    xml_int = '<root><value>123</value></root>'
    root_int = etree.XML(xml_int, parser=None)
    proto_int = union_module.Root(root_int)
    expected_proto_int = text_format.Parse('value: "123"', union_pb2.Root())
    assert proto_int == expected_proto_int

    # Test with a string value
    xml_string = '<root><value>hello</value></root>'
    root_string = etree.XML(xml_string, parser=None)
    proto_string = union_module.Root(root_string)
    expected_proto_string = text_format.Parse('value: "hello"', union_pb2.Root())
    assert proto_string == expected_proto_string


_CHOICE_XSD = """
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">

  <xs:complexType name="CreditCardType">
    <xs:sequence>
      <xs:element name="cardNumber" type="xs:string"/>
      <xs:element name="expiryDate" type="xs:string"/>
    </xs:sequence>
  </xs:complexType>

  <xs:complexType name="BankAccountType">
    <xs:sequence>
      <xs:element name="accountNumber" type="xs:string"/>
      <xs:element name="bankName" type="xs:string"/>
    </xs:sequence>
  </xs:complexType>

  <xs:complexType name="PaymentMethod">
    <xs:choice>
      <xs:element name="creditCard" type="CreditCardType"/>
      <xs:element name="bankAccount" type="BankAccountType"/>
    </xs:choice>
  </xs:complexType>

  <xs:element name="payment" type="PaymentMethod"/>

</xs:schema>
"""

_CHOICE_XML_CREDIT_CARD = """
<payment>
  <creditCard>
    <cardNumber>1234-5678-9012-3456</cardNumber>
    <expiryDate>12/25</expiryDate>
  </creditCard>
</payment>
"""

_CHOICE_XML_BANK_ACCOUNT = """
<payment>
  <bankAccount>
    <accountNumber>987654321</accountNumber>
    <bankName>MyBank</bankName>
  </bankAccount>
</payment>
"""

_CHOICE_PROTO_CREDIT_CARD = """
credit_card {
  card_number: "1234-5678-9012-3456"
  expiry_date: "12/25"
}
"""

_CHOICE_PROTO_BANK_ACCOUNT = """
bank_account {
  account_number: "987654321"
  bank_name: "MyBank"
}
"""


def test_xsd_choice(
    py_converter_module_factory: conftest.PyConverterModuleFactory,
) -> None:
    choice_module = py_converter_module_factory(
        _CHOICE_XSD,
        proto_namespace='choice',
        py_module='choice',
    )
    choice_pb2 = choice_module.choice_pb2

    # Test with credit card
    root_cc = etree.XML(_CHOICE_XML_CREDIT_CARD, parser=None)
    proto_cc = choice_module.PaymentMethod(root_cc)
    expected_proto_cc = text_format.Parse(
        _CHOICE_PROTO_CREDIT_CARD,
        choice_pb2.PaymentMethod(),
    )
    assert proto_cc == expected_proto_cc

    # Test with bank account
    root_ba = etree.XML(_CHOICE_XML_BANK_ACCOUNT, parser=None)
    proto_ba = choice_module.PaymentMethod(root_ba)
    expected_proto_ba = text_format.Parse(
        _CHOICE_PROTO_BANK_ACCOUNT,
        choice_pb2.PaymentMethod(),
    )
    assert proto_ba == expected_proto_ba


_CHOICE_OCCURS_XSD = """
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">

  <xs:complexType name="CreditCardType">
    <xs:sequence>
      <xs:element name="cardNumber" type="xs:string"/>
      <xs:element name="expiryDate" type="xs:string"/>
    </xs:sequence>
  </xs:complexType>

  <xs:complexType name="BankAccountType">
    <xs:sequence>
      <xs:element name="accountNumber" type="xs:string"/>
      <xs:element name="bankName" type="xs:string"/>
    </xs:sequence>
  </xs:complexType>

  <xs:complexType name="PaymentMethod">
    <xs:choice minOccurs="0" maxOccurs="unbounded">
      <xs:element name="creditCard" type="CreditCardType"/>
      <xs:element name="bankAccount" type="BankAccountType"/>
    </xs:choice>
  </xs:complexType>

  <xs:element name="payment" type="PaymentMethod"/>

</xs:schema>
"""

_CHOICE_OCCURS_XML_EMPTY = """
<payment/>
"""

_CHOICE_OCCURS_XML_ONE = """
<payment>
  <creditCard>
    <cardNumber>1234-5678-9012-3456</cardNumber>
    <expiryDate>12/25</expiryDate>
  </creditCard>
</payment>
"""

_CHOICE_OCCURS_XML_TWO = """
<payment>
  <creditCard>
    <cardNumber>1234-5678-9012-3456</cardNumber>
    <expiryDate>12/25</expiryDate>
  </creditCard>
  <bankAccount>
    <accountNumber>987654321</accountNumber>
    <bankName>MyBank</bankName>
  </bankAccount>
</payment>
"""

_CHOICE_OCCURS_PROTO_EMPTY = """
"""

_CHOICE_OCCURS_PROTO_ONE = """
credit_card {
  card_number: "1234-5678-9012-3456"
  expiry_date: "12/25"
}
"""

_CHOICE_OCCURS_PROTO_TWO = """
credit_card {
  card_number: "1234-5678-9012-3456"
  expiry_date: "12/25"
}
bank_account {
  account_number: "987654321"
  bank_name: "MyBank"
}
"""


def test_xsd_choice_occurs(
    py_converter_module_factory: conftest.PyConverterModuleFactory,
) -> None:
    choice_module = py_converter_module_factory(
        _CHOICE_OCCURS_XSD,
        proto_namespace='choice_occurs',
        py_module='choice_occurs',
    )
    choice_pb2 = choice_module.choice_occurs_pb2

    # Test with empty
    root_empty = etree.XML(_CHOICE_OCCURS_XML_EMPTY, parser=None)
    proto_empty = choice_module.PaymentMethod(root_empty)
    expected_proto_empty = text_format.Parse(
        _CHOICE_OCCURS_PROTO_EMPTY,
        choice_pb2.PaymentMethod(),
    )
    assert proto_empty == expected_proto_empty

    # Test with one
    root_one = etree.XML(_CHOICE_OCCURS_XML_ONE, parser=None)
    proto_one = choice_module.PaymentMethod(root_one)
    expected_proto_one = text_format.Parse(
        _CHOICE_OCCURS_PROTO_ONE,
        choice_pb2.PaymentMethod(),
    )
    assert proto_one == expected_proto_one

    # Test with two
    root_two = etree.XML(_CHOICE_OCCURS_XML_TWO, parser=None)
    proto_two = choice_module.PaymentMethod(root_two)
    expected_proto_two = text_format.Parse(
        _CHOICE_OCCURS_PROTO_TWO,
        choice_pb2.PaymentMethod(),
    )
    assert proto_two == expected_proto_two


_DATE_XSD = """
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="root">
    <xs:complexType>
      <xs:sequence>
        <xs:element name="date" type="xs:date"/>
        <xs:element name="offset_date" type="xs:date"/>
        <xs:element name="naive_date" type="xs:date"/>
        <xs:element name="date_time" type="xs:dateTime"/>
        <xs:element name="offset_date_time" type="xs:dateTime"/>
        <xs:element name="naive_date_time" type="xs:dateTime"/>
      </xs:sequence>
    </xs:complexType>
  </xs:element>
</xs:schema>
"""

_DATE_XML = """
<root>
  <date>2025-07-31Z</date>
  <offset_date>2025-07-31+10:00</offset_date>
  <naive_date>2025-07-31</naive_date>
  <date_time>2025-07-31T01:02:03Z</date_time>
  <offset_date_time>2025-07-31T01:02:03.25+10:00</offset_date_time>
  <naive_date_time>2025-07-31T01:02:03</naive_date_time>
</root>
"""

_DATE_PROTO = """
date {
  seconds: 1753920000
}
offset_date {
  seconds: 1753884000
}
naive_date {
  seconds: 1753920000
}
date_time {
  seconds: 1753923723
}
offset_date_time {
  seconds: 1753887723
  nanos: 250000000
}
naive_date_time {
  seconds: 1753923723
}
"""


def test_xsd_date(
    py_converter_module_factory: conftest.PyConverterModuleFactory,
) -> None:
    date_module = py_converter_module_factory(
        _DATE_XSD,
        proto_namespace='date',
        py_module='date',
    )
    date_pb2 = date_module.date_pb2

    root = etree.XML(_DATE_XML, parser=None)
    proto = date_module.Root(root)
    expected_proto = text_format.Parse(_DATE_PROTO, date_pb2.Root())
    assert proto == expected_proto


_BINARY_XSD = """
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="root">
    <xs:complexType>
      <xs:sequence>
        <xs:element name="encoded" type="xs:base64Binary"/>
        <xs:element name="hex" type="xs:hexBinary"/>
        <xs:element name="empty" type="xs:base64Binary"/>
        <xs:element name="chunk" type="xs:base64Binary" maxOccurs="unbounded"/>
      </xs:sequence>
      <xs:attribute name="digest" type="xs:hexBinary"/>
    </xs:complexType>
  </xs:element>
</xs:schema>
"""

_BINARY_XML = """
<root digest="00ff">
  <encoded>
    aGVsbG8g
    d29ybGQ=
  </encoded>
  <hex> DEADbeef </hex>
  <empty/>
  <chunk>AA==</chunk>
  <chunk>/w==</chunk>
</root>
"""

_BINARY_PROTO = r"""
digest: "\000\377"
encoded: "hello world"
hex: "\336\255\276\357"
chunk: "\000"
chunk: "\377"
"""


def test_xsd_binary(
    py_converter_module_factory: conftest.PyConverterModuleFactory,
) -> None:
    binary_module = py_converter_module_factory(
        _BINARY_XSD,
        proto_namespace='binary',
        py_module='binary',
    )
    binary_pb2 = binary_module.binary_pb2

    root = etree.XML(_BINARY_XML, parser=None)
    proto = binary_module.Root(root)
    expected_proto = text_format.Parse(_BINARY_PROTO, binary_pb2.Root())
    assert proto == expected_proto


@pytest.mark.parametrize(
    ('elem', 'value'),
    [
        ('encoded', 'not*base64'),
        ('encoded', 'aGVsbG8'),
        ('hex', 'abc'),
        ('hex', 'zz'),
    ],
)
def test_xsd_binary_rejects_malformed_value(
    py_converter_module_factory: conftest.PyConverterModuleFactory,
    elem: str,
    value: str,
) -> None:
    binary_module = py_converter_module_factory(
        _BINARY_XSD,
        proto_namespace='binary',
        py_module='binary',
    )
    values = {'encoded': 'AA==', 'hex': '00'} | {elem: value}
    root = etree.XML(
        f'<root><encoded>{values["encoded"]}</encoded><hex>{values["hex"]}</hex><empty/><chunk>AA==</chunk></root>',
        parser=None,
    )
    with pytest.raises(binascii.Error):
        binary_module.Root(root)


_BUILTINS_XSD = """
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="root">
    <xs:complexType>
      <xs:sequence>
        <xs:element name="token" type="xs:token"/>
        <xs:element name="refs" type="xs:IDREFS"/>
        <xs:element name="small" type="xs:byte"/>
        <xs:element name="big" type="xs:unsignedLong"/>
        <xs:element name="ratio" type="xs:float"/>
        <xs:element name="at" type="xs:time"/>
        <xs:element name="span" type="xs:duration"/>
      </xs:sequence>
      <xs:attribute name="year" type="xs:gYear"/>
      <xs:attribute name="port" type="xs:unsignedShort"/>
    </xs:complexType>
  </xs:element>
</xs:schema>
"""

_BUILTINS_XML = """
<root year="2026+10:00" port="8080">
  <token>abc</token>
  <refs>a1 a2 a3</refs>
  <small>-128</small>
  <big>18446744073709551615</big>
  <ratio>0.5</ratio>
  <at>13:20:00.5+10:00</at>
  <span>P1Y2M3DT4H</span>
</root>
"""

_BUILTINS_PROTO = """
year: "2026+10:00"
port: 8080
token: "abc"
refs: "a1 a2 a3"
small: -128
big: 18446744073709551615
ratio: 0.5
at: "13:20:00.5+10:00"
span: "P1Y2M3DT4H"
"""


def test_xsd_builtins(
    py_converter_module_factory: conftest.PyConverterModuleFactory,
) -> None:
    builtins_module = py_converter_module_factory(
        _BUILTINS_XSD,
        proto_namespace='builtins',
        py_module='builtins_converter',
    )
    builtins_pb2 = builtins_module.builtins_pb2

    root = etree.XML(_BUILTINS_XML, parser=None)
    proto = builtins_module.Root(root)
    expected_proto = text_format.Parse(_BUILTINS_PROTO, builtins_pb2.Root())
    assert proto == expected_proto


_MIXED_XSD = """
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="root">
    <xs:complexType mixed="true">
    </xs:complexType>
  </xs:element>
</xs:schema>
"""

_MIXED_XML = """
<root>
  some text
</root>
"""

_MIXED_PROTO = r"""
value: "\n  some text\n"
"""


def test_mixed_content(
    py_converter_module_factory: conftest.PyConverterModuleFactory,
) -> None:
    mixed_module = py_converter_module_factory(
        _MIXED_XSD,
        proto_namespace='mixed',
        py_module='mixed',
    )
    mixed_pb2 = mixed_module.mixed_pb2

    root = etree.XML(_MIXED_XML, parser=None)
    proto = mixed_module.Root(root)
    expected_proto = text_format.Parse(_MIXED_PROTO, mixed_pb2.Root())
    assert proto == expected_proto


_COMPLEX_ENUM_XSD = """
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">

  <xs:simpleType name="StatusType">
    <xs:restriction base="xs:string">
      <xs:enumeration value="active"/>
      <xs:enumeration value="inactive"/>
    </xs:restriction>
  </xs:simpleType>

  <xs:complexType name="Status">
    <xs:simpleContent>
      <xs:extension base="StatusType">
        <xs:attribute name="code" type="xs:int"/>
      </xs:extension>
    </xs:simpleContent>
  </xs:complexType>

  <xs:element name="status" type="Status"/>

</xs:schema>
"""

_COMPLEX_ENUM_XML = '<status code="1">active</status>'

_COMPLEX_ENUM_PROTO = """
value: STATUS_TYPE_ACTIVE
code: 1
"""


def test_complex_enum(
    py_converter_module_factory: conftest.PyConverterModuleFactory,
) -> None:
    module = py_converter_module_factory(
        _COMPLEX_ENUM_XSD,
        proto_namespace='complex_enum',
        py_module='complex_enum',
    )
    pb2_module = module.complex_enum_pb2

    root = etree.XML(_COMPLEX_ENUM_XML, parser=None)
    proto = module.Status(root)
    expected_proto = text_format.Parse(_COMPLEX_ENUM_PROTO, pb2_module.Status())
    assert proto == expected_proto


_MAP_TYPE_XSD = """
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">

  <xs:element name="infon">
    <xs:complexType mixed="true">
      <xs:attribute name="key" type="xs:string" use="required"/>
    </xs:complexType>
  </xs:element>

  <xs:element name="document">
    <xs:complexType>
      <xs:sequence>
        <xs:element minOccurs="0" maxOccurs="unbounded" ref="infon"/>
      </xs:sequence>
    </xs:complexType>
  </xs:element>

</xs:schema>
"""

_MAP_TYPE_XML = """
<document>
  <infon key="foo">bar</infon>
  <infon key="baz">qux</infon>
</document>
"""

_MAP_TYPE_PROTO = """
infon { key: "foo" value: "bar" }
infon { key: "baz" value: "qux" }
"""


def test_map_type(
    py_converter_module_factory: conftest.PyConverterModuleFactory,
) -> None:
    module = py_converter_module_factory(
        _MAP_TYPE_XSD,
        proto_namespace='map_type',
        py_module='map_type',
        config=xsd.Config(
            map_overrides=(
                xsd.MapOverrideConfig(
                    map_type=('Infon',),
                    key_field='key',
                    value_field='value',
                ),
            ),
        ),
    )
    pb2_module = module.map_type_pb2
    assert hasattr(pb2_module, 'Document')
    assert not hasattr(pb2_module, 'Infon')

    root = etree.XML(_MAP_TYPE_XML, parser=None)
    proto = module.Document(root)
    expected_proto = text_format.Parse(_MAP_TYPE_PROTO, pb2_module.Document())
    assert proto == expected_proto


# A repeated choice of several elements, so the converter tests membership in
# a first set of many tags.
_MANY_TAG_CHOICE_XSD = """
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="Doc"><xs:complexType>
    <xs:choice minOccurs="0" maxOccurs="unbounded">
      <xs:element name="alpha" type="xs:string"/>
      <xs:element name="bravo" type="xs:string"/>
      <xs:element name="charlie" type="xs:string"/>
      <xs:element name="delta" type="xs:string"/>
      <xs:element name="echo" type="xs:string"/>
      <xs:element name="foxtrot" type="xs:string"/>
    </xs:choice>
  </xs:complexType></xs:element>
</xs:schema>
"""

_GENERATE_CONVERTER_SCRIPT = """
import io
import sys
from xsdformer.py import xml_converter
from xsdformer.xsd import xsd

type_defs = xsd.process_xsd(io.StringIO(sys.stdin.read()))
print('\\n'.join(xml_converter.generate('doc', type_defs, 'doc_pb2')))
"""


def _generate_converter_with_hash_seed(seed: str) -> str:
    result = subprocess.run(  # noqa: S603
        [sys.executable, '-c', _GENERATE_CONVERTER_SCRIPT],
        input=_MANY_TAG_CHOICE_XSD,
        env={**os.environ, 'PYTHONHASHSEED': seed},
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def test_generated_converter_is_independent_of_hash_seed() -> None:
    # String hashing, and with it set iteration order, varies with PYTHONHASHSEED.
    outputs = {seed: _generate_converter_with_hash_seed(seed) for seed in ('0', '1', '2', '3')}
    assert len(set(outputs.values())) == 1
    assert "{'alpha', 'bravo', 'charlie', 'delta', 'echo', 'foxtrot'}" in outputs['0']

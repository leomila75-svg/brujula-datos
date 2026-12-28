"""Fichas MSCI (UUID en msci.com/documents/10199/) cuyas capturas en el Internet Archive
traen el P/U adelantado de MSCI EMU, China, EM, Colombia o ACWI (como índice propio o comparador)."""
MSCI_ARCHIVO = {
    "EMU": ["7395c222-b136-4372-baa7-a4480d7d003c", "df026570-503f-4787-963b-128ac34010b7",
            "32798bd1-7370-451a-a740-eb31dc40adcd", "14d76463-8492-4ba7-9fff-10a988d67cdf",
            "a4e0ecb2-2899-44ed-a315-fa6e57d43130", "a8c8c545-c42c-4137-88be-922ba81878a0",
            "781997fd-f664-4a94-a1e5-8f943523c143", "71a4ca9a-754d-46cb-a901-9d782931775a",
            "48e1bfe8-5af2-4304-bdf1-e98b0c136940", "8508a1c3-f721-48f1-afc6-a15d095ac70b",
            "8835c87b-017b-41ef-b455-ae35e2f03484", "724f080f-8595-403c-838b-c4f587ecc775",
            "8f81f849-0399-4f76-8f74-2cfe7e5f1fca", "836d1647-816d-44b8-9e62-f99951582aec",
            "fe358c87-a557-4d2a-b1d2-f0c0c96bbdbb", "589f3f16-33b4-430f-9152-bd3ca34595d0",
            "32835be6-bdcc-4549-8737-a1227851b482", "bbc20658-316d-40e5-aa1e-d2c6022bca48",
            "90efe26e-fd16-418b-b43b-0d8670b03cc6", "7a760d48-8914-7ec4-dc34-5b5665865512",
            "aa7c2733-b15c-42cc-8e16-0bc3df5e4ba5", "63de652f-dd43-4e78-9417-4f092c853ba0"],
    "China": ["e67c4c7b-b016-4e59-a460-b42574cde2e6", "9249c230-ad71-44e6-9788-25c45cd56106",
              "99fc47ae-0b1f-fcf5-47b6-91b3abfa8679", "75f73c6a-43cc-0e33-e14b-c389d7acc0d1",
              "97fad85e-b877-4597-80f3-f17a592b502c", "b39c7f2f-21c7-4fb6-9fa3-d0a19babcf17",
              "a2f3125e-56f3-48bf-8aa5-66f780ee4cb3", "be0a68cd-8c8b-4c54-9419-9fc55a44b7f2",
              "8a960593-99bf-4e89-a93d-1e1b15e8c982", "48fade10-3f04-4896-82a2-ca8594bae221",
              "865563d8-581a-4818-b4a5-436eaf5bb7cc", "01d7b3fe-1f9e-4347-9073-7af51fd02ec0",
              "2da7d324-61aa-49eb-8787-1866ebf453d3", "db0bcd1c-9f3b-4735-b30a-5e23b668ff86"],
    "EM_ACWI": ["c0db0a48-01f2-4ba9-ad01-226fd5678111", "a71b65b5-d0ea-4b5c-a709-24b1213bc3c5",
                "aad764ed-657c-4399-8be0-89320ad12547", "8d97d244-4685-4200-a24c-3e2942e3adeb",
                "6b27a137-519a-4bfe-a0bf-43be067b7462"],
    "EMXC": ["b2a52d3e-fda2-a11a-4be6-c92fbf1f74c0", "68ba6e15-672b-4b05-8140-6df3412ac472",
             "27b76ece-e71d-c4ca-edb4-dac5805a2533", "bbe37f1b-0af1-2bd0-91c7-491a4dd591de",
             "6de4c658-d35e-0161-2791-bdea66d65b18", "d7a56a00-be85-ae7c-b4a8-0e904281b48a",
             "34f89baa-1359-8410-9404-6d58980c16b5", "c60781d4-da4c-81c9-d38b-b63c0f8b1f95",
             "fd96ca76-d1c9-5248-a672-08894129e927", "ac4f75e7-2e57-6057-9e79-15d69eb57d8d"],
    "Colombia": ["6386f1c9-ab47-4185-8196-4f0d0ab3d3cc", "3be2c686-0fc9-445e-bd6a-ca2f1fa581a0"],
    # MSCI USA Index (USD), versiones bruta, neta y de precio, y en CAD (encontradas el 15-dic-2026; todas traen
    # P/U y P/U adelantado de MSCI USA, World y ACWI).
    "USA": ["67a768a1-71d0-4bd0-8d7e-f7b53e8d0d9f", "543ede35-09f9-4fa7-84ad-74e6750b2a42",
            "1e6851ab-03b8-4504-b9f3-b8cb91509ede", "471d55eb-ca0b-43c8-882c-ee161de1c422", "255599/msci-usa-index-gross.pdf"],
    # v5.3 (23-dic-2026): Latinoamérica y Asia sin China, por nombre (capturas del Internet Archive).
    "EM_REG": ["255599/msci-emerging-markets-latin-america-index-usd-net.pdf",
               "255599/msci-emerging-markets-asia-ex-china-index-usd-net.pdf",
               # 28-dic-2026: fichas con UUID de MSCI EM Latin America y de índices que la traen como comparador
               # (ex Brasil, 10/40, Selection, ESG, Small Cap, IMI, alto dividendo), para completar su historia.
               "099bb74e-4808-420f-b8b6-28efd0993ea6", "54c23c8a-995b-3dbb-c7b0-1159760837c2", "5b537e9c-ab98-49e4-88b5-bf0aed926b9b",
               "6dd8441c-4916-44ca-8ca5-434ce11a50ac", "9bf2ad79-c7cc-4fc8-837f-de149c6cc773", "784ce921-96fd-4440-87f7-c022a7030672",
               "be637d80-9b88-44cb-864a-0d53c0614d08", "86b47d6c-15bc-4db5-9559-fba460738db5", "cce8363b-5385-4557-867f-aa2fcec6876d",
               "a2cd067c-1993-9961-e81f-6081eca393a3", "62b3ac2c-73e3-4c6d-8fe8-f4f8b069babb", "e296bcd5-2d0a-cb22-e0ed-d193c792bb49",
               "492d554e-4a94-4089-a8cd-9596b9c9c97e", "f4ae9c26-89d5-4a6f-afa0-f72bb04ee212",
               # MSCI EM Asia ex China y su versión 10/40 (que la trae como comparador).
               "8f33501b-2547-4c27-9a0b-a3b0b1bc3b09", "91d29a90-41c8-cb4d-ec2a-a18e8038ecb8", "aecf93bd-deef-02c9-9b1d-f52a3332a4fd"],
    # Fichas con dirección fija (módulo Utilidades, dic-2026): EE.UU. y las de cada región por nombre.
    "Nombres": ["255599/msci-usa-index-usd-net.pdf", "255599/msci-usa-net.pdf", "255599/msci-acwi-net.pdf",
                "255599/msci-emu-index-net.pdf", "255599/msci-china-index-usd-net.pdf",
                "255599/msci-emerging-markets-index-usd-net.pdf", "255599/msci-emerging-markets-ex-china-index-usd-net.pdf"],
}

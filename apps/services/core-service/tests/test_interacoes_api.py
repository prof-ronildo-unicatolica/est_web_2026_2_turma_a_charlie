from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from app.models.hotel import Cidade, Hotel, Quarto
from app.models.interacao import Avaliacao, Reserva
from app.models.servico_adicional import ServicoAdicional
from app.models.tarifa_temporada import TarifaTemporada
from app.models.usuario import Usuario


def criar_hotel_com_quarto(db_session):
    cidade = Cidade(nome="Quixadá", estado="CE")
    db_session.add(cidade)
    db_session.flush()
    hotel = Hotel(nome="Hotel Teste", cidade_id=cidade.id, categoria_estrelas=3)
    db_session.add(hotel)
    db_session.flush()
    quarto = Quarto(
        hotel_id=hotel.id,
        tipo="Standard",
        preco_diaria=Decimal("150.00"),
        max_adultos=2,
        max_criancas=1,
    )
    db_session.add(quarto)
    db_session.commit()
    return hotel, quarto


def token_cliente(client):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "cliente@hotel.com", "senha": "cliente123"},
    )
    return response.json()["access_token"]


def test_criar_reserva_e_impedir_conflito(client, db_session, monkeypatch):
    monkeypatch.setattr('app.api.v1.interacoes.registrar_evento', AsyncMock())
    _, quarto = criar_hotel_com_quarto(db_session)
    token = token_cliente(client)
    headers = {"Authorization": f"Bearer {token}"}
    checkin = date.today() + timedelta(days=10)
    checkout = checkin + timedelta(days=2)
    payload = {
        "quarto_id": str(quarto.id),
        "data_checkin": checkin.isoformat(),
        "data_checkout": checkout.isoformat(),
        "adultos": 2,
        "criancas": 1,
        "idades_criancas": [3],
    }

    primeira = client.post("/api/v1/reservas", json=payload, headers=headers)
    assert primeira.status_code == 201
    assert primeira.json()["valor_total"] == 300.0
    assert primeira.json()["status"] == "pendente"

    conflito = client.post("/api/v1/reservas", json=payload, headers=headers)
    assert conflito.status_code == 409


def test_favoritos_persistem_na_conta(client, db_session, monkeypatch):
    monkeypatch.setattr('app.api.v1.interacoes.registrar_evento', AsyncMock())
    hotel, _ = criar_hotel_com_quarto(db_session)
    headers = {"Authorization": f"Bearer {token_cliente(client)}"}

    adicionar = client.put(f"/api/v1/favoritos/{hotel.id}", headers=headers)
    assert adicionar.status_code == 200
    assert adicionar.json()["hotel_id"] == str(hotel.id)

    listar = client.get("/api/v1/favoritos", headers=headers)
    assert listar.status_code == 200
    assert [item["hotel_id"] for item in listar.json()] == [str(hotel.id)]

    remover = client.delete(f"/api/v1/favoritos/{hotel.id}", headers=headers)
    assert remover.status_code == 204


def test_avaliacao_exige_hospedagem_concluida(client, db_session, monkeypatch):
    monkeypatch.setattr('app.api.v1.interacoes.registrar_evento', AsyncMock())
    hotel, quarto = criar_hotel_com_quarto(db_session)
    usuario = db_session.query(Usuario).filter_by(email="cliente@hotel.com").first()
    checkout = date.today() - timedelta(days=1)
    checkin = checkout - timedelta(days=2)
    reserva = Reserva(
        usuario_id=usuario.id,
        hotel_id=hotel.id,
        quarto_id=quarto.id,
        data_checkin=checkin,
        data_checkout=checkout,
        adultos=1,
        criancas=0,
        status="confirmada",
        valor_total=300.0,
    )
    db_session.add(reserva)
    db_session.commit()
    headers = {"Authorization": f"Bearer {token_cliente(client)}"}

    response = client.post(
        "/api/v1/avaliacoes",
        json={"hotel_id": str(hotel.id), "nota": 5, "comentario": "Excelente estadia."},
        headers=headers,
    )
    assert response.status_code == 201
    assert response.json()["nota"] == 5

def test_criar_reserva_com_early_checkin_aplica_taxa(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(
        "app.api.v1.interacoes.registrar_evento",
        AsyncMock(),
    )

    _, quarto = criar_hotel_com_quarto(db_session)
    token = token_cliente(client)

    checkin = date.today() + timedelta(days=10)
    checkout = checkin + timedelta(days=2)

    response = client.post(
        "/api/v1/reservas",
        json={
            "quarto_id": str(quarto.id),
            "data_checkin": checkin.isoformat(),
            "data_checkout": checkout.isoformat(),
            "adultos": 2,
            "criancas": 0,
            "early_checkin": True,
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 201

    # Duas diárias de R$ 150 = R$ 300
    # Early check-in: adicional de 30% = R$ 90
    # Total esperado = R$ 390
    assert Decimal(
        str(response.json()["valor_total"])
    ) == Decimal("390.00")

    reserva = db_session.query(Reserva).one()
    assert reserva.early_checkin is True

def test_criar_reserva_com_late_checkout_aplica_taxa(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(
        "app.api.v1.interacoes.registrar_evento",
        AsyncMock(),
    )

    _, quarto = criar_hotel_com_quarto(db_session)
    token = token_cliente(client)

    checkin = date.today() + timedelta(days=10)
    checkout = checkin + timedelta(days=2)

    response = client.post(
        "/api/v1/reservas",
        json={
            "quarto_id": str(quarto.id),
            "data_checkin": checkin.isoformat(),
            "data_checkout": checkout.isoformat(),
            "adultos": 2,
            "criancas": 0,
            "late_checkout": True,
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 201

    # Duas diárias: R$ 300
    # Late checkout (30%): R$ 90
    # Total esperado: R$ 390
    assert Decimal(
        str(response.json()["valor_total"])
    ) == Decimal("390.00")

    reserva = db_session.query(Reserva).one()
    assert reserva.late_checkout is True


def test_criar_reserva_nao_reembolsavel_aplica_desconto(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(
        "app.api.v1.interacoes.registrar_evento",
        AsyncMock(),
    )

    _, quarto = criar_hotel_com_quarto(db_session)
    token = token_cliente(client)

    checkin = date.today() + timedelta(days=10)
    checkout = checkin + timedelta(days=2)

    response = client.post(
        "/api/v1/reservas",
        json={
            "quarto_id": str(quarto.id),
            "data_checkin": checkin.isoformat(),
            "data_checkout": checkout.isoformat(),
            "adultos": 2,
            "criancas": 0,
            "nao_reembolsavel": True,
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 201

    # Duas diárias: R$ 300
    # Desconto de 10%: R$ 30
    # Total esperado: R$ 270
    assert Decimal(
        str(response.json()["valor_total"])
    ) == Decimal("270.00")

    reserva = db_session.query(Reserva).one()
    assert reserva.nao_reembolsavel is True


def test_criar_reserva_com_servicos_adicionais(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(
        "app.api.v1.interacoes.registrar_evento",
        AsyncMock(),
    )

    _, quarto = criar_hotel_com_quarto(db_session)
    token = token_cliente(client)

    servico = ServicoAdicional(
        nome="Cafe da manha",
        preco=Decimal("50.00"),
    )

    db_session.add(servico)
    db_session.commit()
    db_session.refresh(servico)

    checkin = date.today() + timedelta(days=10)
    checkout = checkin + timedelta(days=2)

    response = client.post(
        "/api/v1/reservas",
        json={
            "quarto_id": str(quarto.id),
            "data_checkin": checkin.isoformat(),
            "data_checkout": checkout.isoformat(),
            "adultos": 2,
            "criancas": 0,
            "servicos_adicionais_ids": [servico.id],
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 201
    assert Decimal(
        str(response.json()["valor_total"])
    ) == Decimal("350.00")

    esperado = [
        {
            "id": servico.id,
            "nome": "Cafe da manha",
            "preco": "50.00",
        }
    ]

    assert response.json()["servicos_contratados"] == esperado

    reserva = db_session.query(Reserva).one()
    assert reserva.servicos_contratados == esperado

    servico.preco = Decimal("80.00")
    db_session.commit()
    db_session.expire_all()

    assert reserva.servicos_contratados == esperado
    assert reserva.valor_total == Decimal("350.00")

    consulta = client.get(
        "/api/v1/reservas/minhas",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert consulta.status_code == 200
    assert consulta.json()[0]["servicos_contratados"] == esperado


def test_criar_reserva_com_servico_inexistente(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(
        "app.api.v1.interacoes.registrar_evento",
        AsyncMock(),
    )

    _, quarto = criar_hotel_com_quarto(db_session)
    token = token_cliente(client)

    checkin = date.today() + timedelta(days=10)
    checkout = checkin + timedelta(days=2)

    response = client.post(
        "/api/v1/reservas",
        json={
            "quarto_id": str(quarto.id),
            "data_checkin": checkin.isoformat(),
            "data_checkout": checkout.isoformat(),
            "adultos": 2,
            "criancas": 0,
            "servicos_adicionais_ids": [999999],
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 422
    assert db_session.query(Reserva).count() == 0


def test_criar_reserva_com_servicos_duplicados(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(
        "app.api.v1.interacoes.registrar_evento",
        AsyncMock(),
    )

    _, quarto = criar_hotel_com_quarto(db_session)
    token = token_cliente(client)

    servico = ServicoAdicional(
        nome="Cafe da manha",
        preco=Decimal("50.00"),
    )

    db_session.add(servico)
    db_session.commit()
    db_session.refresh(servico)

    checkin = date.today() + timedelta(days=10)
    checkout = checkin + timedelta(days=2)

    response = client.post(
        "/api/v1/reservas",
        json={
            "quarto_id": str(quarto.id),
            "data_checkin": checkin.isoformat(),
            "data_checkout": checkout.isoformat(),
            "adultos": 2,
            "criancas": 0,
            "servicos_adicionais_ids": [
                servico.id,
                servico.id,
            ],
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 422
    assert db_session.query(Reserva).count() == 0


@pytest.mark.parametrize(
    ("idade", "esperado"),
    [
        (0, "300.00"),
        (5, "300.00"),
        (6, "375.00"),
        (12, "375.00"),
    ],
)
def test_criar_reserva_com_idades_criancas(
    client, db_session, monkeypatch, idade, esperado
):
    monkeypatch.setattr(
        "app.api.v1.interacoes.registrar_evento",
        AsyncMock(),
    )

    _, quarto = criar_hotel_com_quarto(db_session)
    token = token_cliente(client)

    checkin = date.today() + timedelta(days=10)
    checkout = checkin + timedelta(days=2)

    response = client.post(
        "/api/v1/reservas",
        json={
            "quarto_id": str(quarto.id),
            "data_checkin": checkin.isoformat(),
            "data_checkout": checkout.isoformat(),
            "adultos": 2,
            "criancas": 1,
            "idades_criancas": [idade],
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 201
    assert Decimal(
        str(response.json()["valor_total"])
    ) == Decimal(esperado)

    assert response.json()["idades_criancas"] == [idade]

    reserva = db_session.query(Reserva).one()
    assert reserva.idades_criancas == [idade]


@pytest.mark.parametrize(
    ("quantidade", "idades"),
    [
        (1, []),
        (0, [8]),
        (1, [-1]),
        (1, [13]),
        (1, [True]),
        (1, ["8"]),
        (1, [8.5]),
        (1, None),
    ],
)
def test_criar_reserva_com_idades_invalidas(
    client, db_session, monkeypatch, quantidade, idades
):
    monkeypatch.setattr(
        "app.api.v1.interacoes.registrar_evento",
        AsyncMock(),
    )

    _, quarto = criar_hotel_com_quarto(db_session)
    token = token_cliente(client)

    checkin = date.today() + timedelta(days=10)
    checkout = checkin + timedelta(days=2)

    payload = {
        "quarto_id": str(quarto.id),
        "data_checkin": checkin.isoformat(),
        "data_checkout": checkout.isoformat(),
        "adultos": 2,
        "criancas": quantidade,
    }

    if idades is not None:
        payload["idades_criancas"] = idades

    response = client.post(
        "/api/v1/reservas",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 422
    assert db_session.query(Reserva).count() == 0


def test_criar_reserva_com_precificacao_completa(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(
        "app.api.v1.interacoes.registrar_evento",
        AsyncMock(),
    )

    _, quarto = criar_hotel_com_quarto(db_session)
    token = token_cliente(client)

    checkin = date.today() + timedelta(days=10)
    checkout = checkin + timedelta(days=2)

    temporada = TarifaTemporada(
        nome="Alta temporada",
        data_inicio=checkin,
        data_fim=checkout,
        percentual=Decimal("20.00"),
    )

    servico = ServicoAdicional(
        nome="Cafe da manha",
        preco=Decimal("50.00"),
    )

    db_session.add_all([temporada, servico])
    db_session.commit()
    db_session.refresh(servico)

    response = client.post(
        "/api/v1/reservas",
        json={
            "quarto_id": str(quarto.id),
            "data_checkin": checkin.isoformat(),
            "data_checkout": checkout.isoformat(),
            "adultos": 2,
            "criancas": 1,
            "idades_criancas": [8],
            "early_checkin": True,
            "late_checkout": True,
            "nao_reembolsavel": True,
            "servicos_adicionais_ids": [servico.id],
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 201

    assert Decimal(
        str(response.json()["valor_total"])
    ) == Decimal("671.40")

    reserva = db_session.query(Reserva).one()

    assert reserva.valor_total == Decimal("671.40")
    assert reserva.early_checkin is True
    assert reserva.late_checkout is True
    assert reserva.nao_reembolsavel is True
    assert reserva.idades_criancas == [8]

    assert reserva.servicos_contratados == [
        {
            "id": servico.id,
            "nome": "Cafe da manha",
            "preco": "50.00",
        }
    ]



def test_usuario_nao_pode_avaliar_hotel_duas_vezes(client, db_session, monkeypatch):
    monkeypatch.setattr('app.api.v1.interacoes.registrar_evento', AsyncMock())
    hotel, quarto = criar_hotel_com_quarto(db_session)
    usuario = db_session.query(Usuario).filter_by(email="cliente@hotel.com").first()
    checkout = date.today() - timedelta(days=1)
    checkin = checkout - timedelta(days=2)
    db_session.add(Reserva(
        usuario_id=usuario.id,
        hotel_id=hotel.id,
        quarto_id=quarto.id,
        data_checkin=checkin,
        data_checkout=checkout,
        adultos=1,
        criancas=0,
        status="confirmada",
        valor_total=300.0,
    ))
    db_session.add(Avaliacao(
        usuario_id=usuario.id,
        hotel_id=hotel.id,
        nota=4,
        comentario="Boa hospedagem.",
    ))
    db_session.commit()
    headers = {"Authorization": f"Bearer {token_cliente(client)}"}

    response = client.post(
        "/api/v1/avaliacoes",
        json={"hotel_id": str(hotel.id), "nota": 5, "comentario": "Excelente estadia."},
        headers=headers,
    )

    assert response.status_code == 409
    assert db_session.query(Avaliacao).filter_by(usuario_id=usuario.id, hotel_id=hotel.id).count() == 1



@pytest.mark.parametrize("nota", [0, 6])
def test_avaliacao_rejeita_nota_fora_do_intervalo(client, db_session, monkeypatch, nota):
    monkeypatch.setattr('app.api.v1.interacoes.registrar_evento', AsyncMock())
    hotel, _ = criar_hotel_com_quarto(db_session)
    headers = {"Authorization": f"Bearer {token_cliente(client)}"}

    response = client.post(
        "/api/v1/avaliacoes",
        json={"hotel_id": str(hotel.id), "nota": nota, "comentario": "Teste de validação."},
        headers=headers,
    )

    assert response.status_code == 422
    assert db_session.query(Avaliacao).count() == 0

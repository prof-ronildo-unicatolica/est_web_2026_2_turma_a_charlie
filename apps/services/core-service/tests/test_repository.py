
import uuid

from app.repositories.tutorial_repository import TutorialRepository


def test_create_professor_in_repository(db_session):
    repo = TutorialRepository(db_session)
    prof = repo.create_professor(
        nome="Professor de Teste",
        email="teste@unicatolica.edu.br",
        sala="Sala Teste, Bloco T",
        biografia="Uma biografia de teste.",
    )

    assert prof.id is not None
    assert prof.nome == "Professor de Teste"
    assert prof.email == "teste@unicatolica.edu.br"
    assert prof.detalhe is not None
    assert prof.detalhe.sala == "Sala Teste, Bloco T"
    assert prof.detalhe.biografia == "Uma biografia de teste."


def test_get_professor_by_id_in_repository(db_session):
    repo = TutorialRepository(db_session)
    created_prof = repo.create_professor(
        nome="Outro Prof",
        email="outro@unicatolica.edu.br",
        sala="Sala B",
    )

    fetched_prof = repo.get_professor_by_id(created_prof.id)

    assert fetched_prof is not None
    assert fetched_prof.id == created_prof.id
    assert fetched_prof.nome == "Outro Prof"


def test_get_professor_by_id_not_found(db_session):
    repo = TutorialRepository(db_session)

    professor = repo.get_professor_by_id(uuid.uuid4())

    assert professor is None


def test_create_professor_without_biografia(db_session):
    repo = TutorialRepository(db_session)

    professor = repo.create_professor(
        nome="Professor sem biografia",
        email="sem.bio@unicatolica.edu.br",
        sala="Sala C",
    )

    assert professor.id is not None
    assert professor.detalhe is not None
    assert professor.detalhe.biografia is None


def test_create_disciplina_in_repository(db_session):
    repo = TutorialRepository(db_session)

    professor = repo.create_professor(
        nome="Professor de Sistemas",
        email="sistemas@unicatolica.edu.br",
        sala="Sala D",
    )

    disciplina = repo.create_disciplina(
        nome="Sistemas Distribuidos",
        ano=2026,
        semestre=2,
        professor_id=professor.id,
    )

    assert disciplina.id is not None
    assert disciplina.nome == "Sistemas Distribuidos"
    assert disciplina.ano == 2026
    assert disciplina.semestre == 2
    assert disciplina.professor_id == professor.id


def test_create_disciplina_with_string_uuid(db_session):
    repo = TutorialRepository(db_session)

    professor = repo.create_professor(
        nome="Professor de Big Data",
        email="bigdata@unicatolica.edu.br",
        sala="Sala E",
    )

    disciplina = repo.create_disciplina(
        nome="Big Data",
        ano=2026,
        semestre=2,
        professor_id=str(professor.id),
    )

    assert disciplina.id is not None
    assert disciplina.professor_id == professor.id


def test_get_professores_with_details(db_session):
    repo = TutorialRepository(db_session)

    professor = repo.create_professor(
        nome="Professor de Programacao",
        email="programacao@unicatolica.edu.br",
        sala="Sala F",
    )

    professores = repo.get_professor_with_details()

    encontrado = next(
        (prof for prof in professores if prof.id == professor.id),
        None,
    )

    assert encontrado is not None
    assert encontrado.detalhe is not None
    assert encontrado.detalhe.sala == "Sala F"


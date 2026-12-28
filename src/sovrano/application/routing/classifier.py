# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import math
import re
import unicodedata
import zlib
from dataclasses import dataclass

from sovrano.application.config import RoutingConfig
from sovrano.domain.entities import ChatMessage, TaskProfile

VECTOR_DIMENSIONS = 768
TOKEN_PATTERN = re.compile(r"[a-z0-9_]+")
WORD_PATTERN = re.compile(r"[a-z0-9]+")
CODE_BLOCK_PATTERN = re.compile(r"```|<code>|~~~|</code>")
SQL_PATTERN = re.compile(
    r"\b(select\s+.+\s+from|insert\s+into|delete\s+from|update\s+\w+\s+set|"
    r"create\s+table|alter\s+table|drop\s+table|group\s+by|order\s+by|left\s+join|inner\s+join)\b",
    re.DOTALL,
)
CODE_SYNTAX_PATTERN = re.compile(
    r"(=>|::|\bdef\s+\w+\(|\bfunction\s+\w+\(|\bclass\s+\w+|#include\b|"
    r"\bimport\s+[\w.]+|\bfrom\s+[\w.]+\s+import\b|\bconst\s+\w+\s*=|"
    r"\bpublic\s+static\b|\bconsole\.log\(|\btry\s*\{|\bcatch\s*\(|"
    r"\breturn\s+[\w\"'(]|\bselect\b.+\bfrom\b)",
    re.IGNORECASE,
)
STACK_TRACE_PATTERN = re.compile(
    r"(traceback \(most recent call last\)|stack trace|"
    r"at\s+[\w.$]+\([^)]*\.(?:java|kt|js|ts|tsx|py):\d+\)|"
    r"\b(?:nullpointerexception|typeerror|valueerror|referenceerror|syntaxerror|segmentation fault)\b)",
    re.IGNORECASE,
)
BUILD_VERBS = {
    "implemente",
    "implementar",
    "crie",
    "criar",
    "escreva",
    "escrever",
    "desenvolva",
    "desenvolver",
    "refatore",
    "refatorar",
    "construa",
    "construir",
    "codifique",
    "write",
    "create",
    "build",
    "develop",
    "implement",
    "code",
}
TECHNICAL_NOUNS = {
    "funcao",
    "function",
    "endpoint",
    "api",
    "componente",
    "component",
    "classe",
    "class",
    "script",
    "query",
    "sql",
    "consulta",
    "modulo",
    "modular",
    "servico",
    "service",
    "algoritmo",
    "teste",
    "test",
    "migracao",
    "migration",
    "pipeline",
}
ERROR_TERMS = {
    "erro",
    "error",
    "bug",
    "defeito",
    "falha",
    "excecao",
    "exception",
    "nullpointerexception",
    "typeerror",
    "valueerror",
    "referenceerror",
    "syntaxerror",
    "traceback",
    "stacktrace",
    "compile",
    "compilacao",
}
FIX_VERBS = {
    "corrija",
    "corrigir",
    "conserte",
    "consertar",
    "fix",
    "resolva",
    "resolver",
    "debug",
    "depure",
    "depurar",
}
FILE_EXTENSION_PATTERN = re.compile(
    r"[\w./\\-]+\.(?:py|ts|tsx|js|jsx|java|kt|go|rs|cpp|cs|php|rb|sql|json|yaml|yml|html|css|sh|ps1|dockerfile)\b"
)
FOLLOW_UP_PATTERN = re.compile(
    r"^(e\s|e,|corrija|conserte|continue|refaca|melhore|adicione|remova|ajuste|"
    r"altere|otimize|explique melhor|como assim|pode mostrar|agora|tambem|teste|rode|"
    r"implemente|aplique|transforme|converta|mude|troque|finalize|termine|prossiga|"
    r"fix it|continue|now|also|improve|change|update|refactor|test it|run it)\b"
)
GREETING_PATTERN = re.compile(
    r"^(ola|oi|bom dia|boa tarde|boa noite|hey|hi|hello|obrigado|obrigada|valeu)\b"
)
QUESTION_PATTERN = re.compile(r"\?")
SENTENCE_SPLIT_PATTERN = re.compile(r"[.!?;\n]+")

CODE_LEXICON: dict[str, float] = {
    "codigo": 0.18,
    "code": 0.15,
    "bug": 0.2,
    "erro": 0.12,
    "error": 0.12,
    "defeito": 0.14,
    "conserte": 0.14,
    "consulta": 0.14,
    "exception": 0.18,
    "excecao": 0.18,
    "stack": 0.12,
    "compilacao": 0.16,
    "compilar": 0.16,
    "compile": 0.16,
    "funcao": 0.16,
    "function": 0.16,
    "classe": 0.14,
    "class": 0.14,
    "metodo": 0.12,
    "variavel": 0.1,
    "variaveis": 0.1,
    "sql": 0.25,
    "query": 0.14,
    "banco": 0.12,
    "database": 0.12,
    "api": 0.16,
    "endpoint": 0.18,
    "refatorar": 0.25,
    "refatore": 0.25,
    "refactor": 0.25,
    "refatoracao": 0.22,
    "teste": 0.14,
    "testes": 0.14,
    "test": 0.14,
    "tests": 0.14,
    "unitario": 0.16,
    "deploy": 0.12,
    "docker": 0.16,
    "dockerfile": 0.18,
    "regex": 0.18,
    "regexp": 0.18,
    "python": 0.16,
    "javascript": 0.16,
    "typescript": 0.16,
    "java": 0.14,
    "react": 0.14,
    "fastapi": 0.16,
    "node": 0.1,
    "git": 0.12,
    "github": 0.1,
    "repositorio": 0.14,
    "repository": 0.1,
    "frontend": 0.16,
    "backend": 0.16,
    "algoritmo": 0.12,
    "script": 0.16,
    "componente": 0.12,
    "component": 0.12,
    "terminal": 0.12,
    "lambda": 0.14,
    "json": 0.12,
    "yaml": 0.12,
    "html": 0.12,
    "css": 0.12,
}

PLAN_LEXICON = {
    "projete",
    "projetar",
    "planeje",
    "planejar",
    "planejamento",
    "arquitete",
    "arquitetar",
    "arquitetura",
    "desenhe",
    "desenhar",
    "defina",
    "especifique",
    "roadmap",
    "plano",
    "design",
    "architecture",
    "plan",
}
BUILD_LEXICON = {
    "implemente",
    "implementar",
    "implementacao",
    "construa",
    "construir",
    "construcao",
    "crie",
    "criar",
    "desenvolva",
    "desenvolver",
    "desenvolvimento",
    "escreva",
    "escrever",
    "codifique",
    "codificar",
    "entregue",
    "entregar",
    "build",
    "implement",
    "implementation",
    "create",
    "develop",
    "development",
    "write",
    "code",
    "refatore",
    "corrija",
}
DELIVERABLE_PAIRS = [
    ({"frontend", "front"}, {"backend", "back"}),
    ({"api"}, {"banco", "database", "sql", "modelo", "model"}),
    ({"codigo", "code"}, {"teste", "testes", "test", "tests"}),
    (
        {"arquitetura", "architecture", "plano", "plan"},
        {"implementacao", "codigo", "code", "implemente"},
    ),
    ({"documentacao", "docs"}, {"codigo", "code", "api"}),
]
REASONING_LEXICON = {
    "compare",
    "comparar",
    "comparacao",
    "avalie",
    "avaliar",
    "analise",
    "analisar",
    "analitica",
    "critica",
    "critico",
    "explique",
    "explicar",
    "resolva",
    "resolver",
    "problema",
    "logica",
    "logico",
    "passo",
    "estrategia",
    "riscos",
    "risco",
    "tradeoff",
    "tradeoffs",
    "vantagens",
    "desvantagens",
    "porque",
    "prove",
    "demonstre",
    "derive",
    "otimize",
    "decisao",
}
CONSTRAINT_LEXICON = {
    "deve",
    "devem",
    "precisa",
    "precisam",
    "obrigatorio",
    "obrigatoria",
    "sem",
    "incluindo",
    "limite",
    "maximo",
    "minimo",
    "restricao",
    "restricoes",
    "requisitos",
    "requisito",
    "must",
    "should",
    "required",
    "without",
}
COMPLEXITY_CONNECTORS = {
    "primeiro",
    "segundo",
    "terceiro",
    "depois",
    "em seguida",
    "por fim",
    "alem disso",
    "portanto",
    "entao",
    "assim",
    "compare",
    "avalie",
    "analise",
    "considere",
    "passo a passo",
    "multiplas",
    "varias",
    "etapas",
    "depois de",
}
TOOL_LEXICON = {
    "arquivo",
    "arquivos",
    "file",
    "files",
    "pasta",
    "diretorio",
    "repositorio",
    "repository",
    "pesquise",
    "busque",
    "consulte",
    "execute",
    "executar",
    "rode",
    "rodar",
    "terminal",
    "comando",
    "comandos",
    "github",
    "vscode",
    "mcp",
    "memoria",
    "documento",
    "documentos",
    "pdf",
    "planilha",
    "search",
    "fetch",
    "tool",
    "ferramenta",
    "ferramentas",
}
PT_STOPWORDS = {
    "que",
    "para",
    "com",
    "uma",
    "um",
    "nao",
    "como",
    "meu",
    "minha",
    "voce",
    "por",
    "favor",
    "este",
    "esta",
    "isso",
    "dos",
    "das",
    "the",
    "and",
}
EN_STOPWORDS = {"the", "and", "how", "what", "please", "with", "this", "that", "for", "you", "can"}

PROTOTYPES: dict[str, list[str]] = {
    "code": [
        "corrija este erro no meu código python",
        "crie uma função que valide um CPF",
        "escreva uma consulta SQL que retorne os clientes ativos",
        "refatore este componente React para melhorar a legibilidade",
        "implemente um endpoint FastAPI com validação e testes",
        "meu teste unitário está falhando com NullPointerException",
        "analise este repositório e aponte possíveis bugs",
        "como corrigir um erro de compilação em TypeScript",
        "otimize esta query SQL que está lenta",
        "crie testes automatizados para esta classe",
        "explique o que este trecho de código faz e proponha melhorias",
        "fix this bug in my JavaScript function",
        "write a Python script to parse a CSV file",
        "review this pull request and find defects",
        "crie uma migração de banco de dados com Docker",
        "configure um pipeline de CI para rodar os testes",
    ],
    "general": [
        "olá, tudo bem?",
        "organize minha agenda da semana",
        "me ajude a planejar uma viagem de férias",
        "explique o que é fotossíntese",
        "resuma este texto que eu recebi",
        "quais são minhas prioridades para hoje",
        "me dê ideias para um jantar saudável",
        "escreva uma mensagem educada para meu chefe",
        "quero organizar minhas tarefas pessoais",
        "como posso melhorar meus hábitos de estudo",
        "quais livros você recomenda sobre história",
        "me ajude a montar um treino leve para a semana",
        "quero planejar meu orçamento mensal",
        "explique a diferença entre clima e tempo",
        "hello, how are you today?",
    ],
    "reasoning": [
        "compare as vantagens e desvantagens de duas abordagens",
        "resolva este problema lógico passo a passo",
        "avalie os riscos desta decisão antes de prosseguir",
        "faça uma análise crítica sobre este cenário",
        "explique por que esta estratégia pode falhar",
        "prove que esta afirmação é verdadeira",
        "quais são as implicações éticas desta escolha",
        "derive uma solução considerando as restrições dadas",
        "analise este argumento e identifique premissas frágeis",
        "compare três alternativas e recomende a melhor",
        "explain the tradeoffs between two strategies",
    ],
    "collaboration": [
        "projete a arquitetura de um sistema de cadastro e implemente o backend com testes",
        "planeje e construa uma aplicação completa com frontend e backend",
        "analise os requisitos, desenhe a solução e escreva o código necessário",
        "crie um plano de migração e implemente as alterações no repositório",
        "desenvolva um sistema de gestão de tarefas com API, banco de dados e testes automatizados",
        "projete uma arquitetura de microsserviços e implemente o serviço de autenticação",
        "build and test a full stack feature end to end",
        "plan the architecture and implement a secure notification service",
        "especifique o modelo de dados, crie a API e escreva os testes",
        "faça o planejamento técnico e a implementação completa do módulo de pagamentos",
    ],
}


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(character for character in decomposed if not unicodedata.combining(character))


def normalize_text(text: str) -> str:
    return _strip_accents(text.lower()).strip()


def _hash_feature(feature: str) -> tuple[int, float]:
    checksum = zlib.crc32(feature.encode("utf-8"))
    index = checksum % VECTOR_DIMENSIONS
    sign = 1.0 if checksum & 0x80000000 else -1.0
    return index, sign


def featurize(text: str) -> list[float]:
    normalized = normalize_text(text)
    vector = [0.0] * VECTOR_DIMENSIONS
    tokens = TOKEN_PATTERN.findall(normalized)
    for token in tokens:
        index, sign = _hash_feature(f"w:{token}")
        vector[index] += sign
        if len(token) >= 4:
            for position in range(len(token) - 3):
                gram_index, gram_sign = _hash_feature(f"c:{token[position : position + 4]}")
                vector[gram_index] += 0.25 * gram_sign
    for left, right in zip(tokens, tokens[1:], strict=False):
        index, sign = _hash_feature(f"b:{left}_{right}")
        vector[index] += 0.6 * sign
    norm = math.sqrt(sum(value * value for value in vector))
    if norm > 0:
        vector = [value / norm for value in vector]
    return vector


def _cosine(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=False))


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _contains_phrase(normalized: str, phrase: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", normalized) is not None


@dataclass(frozen=True)
class StructuralSignals:
    code: float
    collaboration: float
    complexity: float
    reasoning: float
    tool_need: float
    general_boost: float


class TaskClassifier:
    def __init__(self, config: RoutingConfig) -> None:
        self._config = config
        self._prototype_vectors, self._centroids = self._build_prototype_index()

    def _build_prototype_index(self) -> tuple[dict[str, list[list[float]]], dict[str, list[float]]]:
        vectors: dict[str, list[list[float]]] = {}
        centroids: dict[str, list[float]] = {}
        for category, examples in PROTOTYPES.items():
            category_vectors = [featurize(example) for example in examples]
            vectors[category] = category_vectors
            centroid = [0.0] * VECTOR_DIMENSIONS
            for vector in category_vectors:
                for index, value in enumerate(vector):
                    centroid[index] += value
            norm = math.sqrt(sum(value * value for value in centroid))
            if norm > 0:
                centroid = [value / norm for value in centroid]
            centroids[category] = centroid
        return vectors, centroids

    def _category_similarities(self, text: str) -> dict[str, float]:
        vector = featurize(text)
        similarities: dict[str, float] = {}
        for category, centroid in self._centroids.items():
            centroid_similarity = _clamp(_cosine(vector, centroid))
            prototype_similarity = max(
                (
                    _clamp(_cosine(vector, prototype))
                    for prototype in self._prototype_vectors[category]
                ),
                default=0.0,
            )
            similarities[category] = _clamp(
                0.45 * centroid_similarity + 0.55 * prototype_similarity
            )
        return similarities

    def _detect_language(self, text: str, tokens: set[str]) -> str:
        en_score = len(tokens & EN_STOPWORDS)
        pt_score = len(tokens & PT_STOPWORDS) + sum(
            1 for token in tokens if any(word in token for word in ("cao", "coes", "nh", "lh"))
        )
        if en_score > pt_score + 1:
            return "en"
        return "pt-BR"

    def _structural_signals(self, text: str) -> StructuralSignals:
        normalized = normalize_text(text)
        tokens = set(WORD_PATTERN.findall(normalized))
        word_count = len(TOKEN_PATTERN.findall(normalized))

        code_signal = 0.0
        if CODE_BLOCK_PATTERN.search(text):
            code_signal += 0.85
        if STACK_TRACE_PATTERN.search(text):
            code_signal += 0.75
        if SQL_PATTERN.search(normalized):
            code_signal += 0.75
        syntax_matches = len(CODE_SYNTAX_PATTERN.findall(text))
        if syntax_matches:
            code_signal += min(0.75, 0.3 + 0.15 * syntax_matches)
        extension_matches = len(FILE_EXTENSION_PATTERN.findall(text))
        if extension_matches:
            code_signal += min(0.5, 0.25 * extension_matches)
        if "`" in text:
            code_signal += 0.2
        if tokens & BUILD_VERBS and tokens & TECHNICAL_NOUNS:
            code_signal += 0.55
        if tokens & ERROR_TERMS and tokens & FIX_VERBS:
            code_signal += 0.45
        lexicon_score = min(
            0.75, sum(weight for term, weight in CODE_LEXICON.items() if term in tokens)
        )
        code_signal += lexicon_score
        code_signal = _clamp(code_signal)

        plan_hits = len(tokens & PLAN_LEXICON)
        build_hits = len(tokens & BUILD_LEXICON)
        deliverable_hits = sum(
            1
            for first_group, second_group in DELIVERABLE_PAIRS
            if (tokens & first_group) and (tokens & second_group)
        )
        if plan_hits and build_hits:
            collaboration_signal = 0.55
        elif plan_hits and deliverable_hits:
            collaboration_signal = 0.3
        else:
            collaboration_signal = 0.0
        collaboration_signal += min(0.35, 0.12 * deliverable_hits)
        if code_signal >= 0.35 and word_count >= 45:
            collaboration_signal += 0.12
        collaboration_signal = _clamp(collaboration_signal)

        sentence_count = len([part for part in SENTENCE_SPLIT_PATTERN.split(text) if part.strip()])
        question_count = len(QUESTION_PATTERN.findall(text))
        connector_hits = sum(
            1 for phrase in COMPLEXITY_CONNECTORS if _contains_phrase(normalized, phrase)
        )
        constraint_hits = len(tokens & CONSTRAINT_LEXICON)
        reasoning_hits = len(tokens & REASONING_LEXICON)
        complexity = _clamp(
            min(0.4, word_count / 300)
            + (0.15 if sentence_count >= 3 else 0.05 if sentence_count == 2 else 0.0)
            + (0.1 if question_count >= 2 else 0.0)
            + min(0.3, 0.1 * connector_hits)
            + min(0.15, 0.05 * constraint_hits)
            + min(0.2, 0.06 * deliverable_hits)
        )
        reasoning_signal = _clamp(min(0.75, 0.16 * reasoning_hits) + 0.1 * connector_hits)
        tool_hits = len(tokens & TOOL_LEXICON)
        tool_need = _clamp(0.25 * tool_hits)
        general_boost = 0.25 if GREETING_PATTERN.search(normalized) else 0.0
        if word_count <= 6:
            general_boost += 0.08
        return StructuralSignals(
            code=code_signal,
            collaboration=collaboration_signal,
            complexity=complexity,
            reasoning=reasoning_signal,
            tool_need=tool_need,
            general_boost=_clamp(general_boost),
        )

    def _profile_for_text(self, text: str, *, context_inherited: bool = False) -> TaskProfile:
        similarities = self._category_similarities(text)
        structural = self._structural_signals(text)
        normalized = normalize_text(text)
        tokens = set(WORD_PATTERN.findall(normalized))
        classifier_weight = self._config.classifier_weight
        structure_weight = self._config.structure_weight
        total_weight = classifier_weight + structure_weight or 1.0
        cw = classifier_weight / total_weight
        sw = structure_weight / total_weight

        code_score = _clamp(cw * similarities["code"] + sw * structural.code)
        general_score = _clamp(
            cw * similarities["general"] + sw * structural.general_boost + 0.25 * (1.0 - code_score)
        )
        reasoning_score = _clamp(
            cw * similarities["reasoning"]
            + sw * max(structural.reasoning, structural.complexity * 0.7)
        )
        collaboration_base = max(
            similarities["collaboration"],
            0.5 * (similarities["code"] + similarities["reasoning"]),
        )
        collaboration_score = _clamp(cw * collaboration_base + sw * structural.collaboration)
        language = self._detect_language(text, tokens)
        return TaskProfile(
            code_score=round(code_score, 4),
            general_score=round(general_score, 4),
            reasoning_score=round(reasoning_score, 4),
            collaboration_score=round(collaboration_score, 4),
            complexity_score=round(structural.complexity, 4),
            tool_need_score=round(structural.tool_need, 4),
            language=language,
            context_inherited=context_inherited,
            signals={
                "similarity_code": round(similarities["code"], 4),
                "similarity_general": round(similarities["general"], 4),
                "similarity_reasoning": round(similarities["reasoning"], 4),
                "similarity_collaboration": round(similarities["collaboration"], 4),
                "structural_code": round(structural.code, 4),
                "structural_collaboration": round(structural.collaboration, 4),
                "structural_complexity": round(structural.complexity, 4),
                "structural_reasoning": round(structural.reasoning, 4),
                "structural_tool_need": round(structural.tool_need, 4),
            },
        )

    def analyze(self, messages: list[ChatMessage], user_text: str) -> TaskProfile:
        normalized = normalize_text(user_text)
        tokens = WORD_PATTERN.findall(normalized)
        previous_user_messages = [
            message.content.strip()
            for message in messages
            if message.role == "user"
            and message.content.strip()
            and message.content.strip() != user_text.strip()
        ]
        is_follow_up = len(tokens) <= 16 or FOLLOW_UP_PATTERN.search(normalized) is not None
        if self._config.inherit_context and previous_user_messages and is_follow_up:
            recent_user = previous_user_messages[-1][:4000]
            recent_assistant_code = any(
                message.role == "assistant" and "```" in (message.content or "")
                for message in messages[-4:]
            )
            combined = f"{recent_user}\n{user_text}"
            profile = self._profile_for_text(combined, context_inherited=True)
            if recent_assistant_code:
                profile.code_score = round(_clamp(profile.code_score + 0.12), 4)
                profile.signals["assistant_code_context"] = 1.0
            return profile
        return self._profile_for_text(user_text)

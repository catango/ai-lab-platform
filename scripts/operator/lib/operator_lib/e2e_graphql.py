"""The GraphQL documents that the end-to-end run may send (CR-39 design 15.4 G-5, plan row 11): a fixed set, compared with the query text.

The five `TEMPLATE_*` documents are the ones that the scripts of the template send through the credential broker, copied from
`scripts/lib/cr_tools/client.py` of the template (the pin is `v0.1.1` since row 14, and the pin PR compared them with that file). `THREADS`
is the engine's own read of the review threads of S8: it also asks for the REST id of each comment, which the template's query does not. A document
that reads a repository must name it in the variables `owner` and `name` (`kind` "repo"); one that works by node ID (`kind` "node") can only be held
to its exact text, the exact set of its variables, and the shape of their values: the repository of such a call is fixed by the earlier read of this
run's own PR, which the client cannot check.
"""
import math
import re

TEMPLATE_THREADS = (
    'query($owner: String!, $name: String!, $number: Int!, $after: String) { repository(owner: $owner, name: $name) { '
    'pullRequest(number: $number) { reviewThreads(first: 50, after: $after) { pageInfo { hasNextPage endCursor } nodes { id isResolved '
    'isOutdated path line originalLine comments(first: 50) { totalCount nodes { id body lastEditedAt includesCreatedEdit author { login'
    ' __typename ... on User { databaseId } ... on Bot { databaseId } } editor { login __typename ... on User { databaseId } ... on Bot'
    ' { databaseId } } userContentEdits(first: 20) { totalCount pageInfo { hasNextPage } nodes { editor { login __typename ... on User '
    '{ databaseId } ... on Bot { databaseId } } } } } } } } } } }'
)

TEMPLATE_REVIEWS = (
    'query($owner: String!, $name: String!, $number: Int!, $after: String) { repository(owner: $owner, name: $name) { '
    'pullRequest(number: $number) { reviews(first: 50, after: $after) { totalCount pageInfo { hasNextPage endCursor } nodes { id state '
    'body lastEditedAt includesCreatedEdit author { login __typename ... on User { databaseId } ... on Bot { databaseId } } editor { '
    'login __typename ... on User { databaseId } ... on Bot { databaseId } } userContentEdits(first: 20) { totalCount pageInfo { '
    'hasNextPage } nodes { editor { login __typename ... on User { databaseId } ... on Bot { databaseId } } } } } } } } }'
)

TEMPLATE_NODE = (
    'query($id: ID!) { node(id: $id) { __typename ... on PullRequestReviewThread { pullRequest { number repository { nameWithOwner } } '
    '} } }'
)

TEMPLATE_REPLY = (
    'mutation($thread: ID!, $body: String!) { addPullRequestReviewThreadReply(input: {pullRequestReviewThreadId: $thread, body: $body})'
    ' { comment { id } } }'
)

TEMPLATE_READY = (
    'mutation($id: ID!) { markPullRequestReadyForReview(input: {pullRequestId: $id}) { pullRequest { isDraft } } }'
)

THREADS = (
    "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, name: $name) { pullRequest(number: $number) "
    "{ reviewThreads(first: 50) { nodes { id isResolved comments(first: 20) { nodes { databaseId body lastEditedAt author { login } "
    "editor { login } userContentEdits(first: 20) { totalCount } } } } } } } }"
)

# text -> (kind, the exact variable names)
DOCUMENTS = {
    THREADS: ("repo", {"owner", "name", "number"}),
    TEMPLATE_THREADS: ("repo", {"owner", "name", "number", "after"}),
    TEMPLATE_REVIEWS: ("repo", {"owner", "name", "number", "after"}),
    TEMPLATE_NODE: ("node", {"id"}),
    TEMPLATE_REPLY: ("node", {"thread", "body"}),
    TEMPLATE_READY: ("node", {"id"}),
}
_NODE_ID = re.compile(r"[A-Za-z0-9_=-]{1,100}")
MAX_BODY = 65536


def violation(body, owner, run):
    """None when `body` is one of the documents above with variables of the right shape for the repository `owner/run`, else (guard, message)
    with fixed text. A body with a key but `query` and `variables`, a query that is not in the set, or a variable that is not expected is refused."""
    if not isinstance(body, dict) or not set(body) <= {"query", "variables"} or not isinstance(body.get("query"), str):
        return "G-7", "a GraphQL body is a query text and its variables, nothing else"
    found = DOCUMENTS.get(body["query"])
    if found is None:
        return "G-7", "this GraphQL document is not one that the run or the template scripts send"
    kind, names = found
    variables = body.get("variables")
    if not isinstance(variables, dict) or not set(variables) <= names:
        return "G-5", "the variables of the document are not the ones it expects"
    required = names - {"after"}
    if not required <= set(variables):
        return "G-5", "a variable of the document is missing"
    if kind == "repo":
        if variables["owner"] != owner or variables["name"] != run:
            return "G-5", "the query names a repository outside this run"
        number = variables["number"]
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            return "G-5", "the pull request number is not a positive integer"
        if variables.get("after") is not None and not (isinstance(variables["after"], str) and _NODE_ID.fullmatch(variables["after"])):
            return "G-5", "the cursor is not a cursor"
        return None
    for key, value in variables.items():
        if not isinstance(value, str) or (key != "body" and not _NODE_ID.fullmatch(value)) or len(value) > MAX_BODY:
            return "G-5", "a variable of the document does not have the shape of an ID or a text"
    return None


# -- the cost of a document in points (CR-39 design 17.3)
_PAGE = re.compile(r"\b(?:first|last)\s*:\s*([0-9]+)")


def cost(document):
    """GitHub's formula as design 17.3 reads it: the requests that the connections of the document need (a connection with `first` or `last` costs
    one request for each node of its parent, and every parent returns the most it can), divided by 100, rounded up, at least 1. A mutation or a
    query without a connection costs 1. Computed from the text, so a changed document changes its cost."""
    # One pass over the characters, no regular expression over the whole text: `args` is the text of the parenthesised group that was closed last,
    # and it counts for the next `{` only when nothing but blanks lies between them (a field with arguments); parentheses nest.
    multiplier, stack, requests = 1, [1], 0
    args, depth, start = None, 0, 0
    for index, char in enumerate(document):
        if depth:
            depth += (char == "(") - (char == ")")
            if depth == 0:
                args = document[start:index]
        elif char == "(":
            depth, start, args = 1, index + 1, None
        elif char == "{":
            page = _PAGE.search(args or "")
            if page:
                requests += multiplier
                multiplier *= int(page.group(1))
            stack.append(multiplier)
            args = None
        elif char == "}":
            if len(stack) > 1:
                stack.pop()
            multiplier = stack[-1]
            args = None
        elif not char.isspace():
            args = None
    return max(1, math.ceil(requests / 100))


# What each GraphQL step of the phase table sends, by the name of the document above (the template script forms and the engine's own step).
FORM_DOCUMENT = {"checkpoint-ready": "TEMPLATE_READY", "threads-list": "TEMPLATE_THREADS", "threads-reply": "TEMPLATE_REPLY"}

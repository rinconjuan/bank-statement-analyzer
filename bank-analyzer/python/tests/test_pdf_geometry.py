from core.pdf_geometry import credit_limits


class Page:
    def __init__(self, words):
        self.words = words

    def extract_words(self, **kwargs):
        return self.words


def word(text, x, y, width=20):
    return dict(text=text, x0=x, x1=x + width, top=y)


def test_limits_use_same_column_and_skip_advances():
    page = Page([
        word('Cupo', 54, 100), word('disponible', 75, 100, 40),
        word('Cupo', 167, 99), word('disponible', 188, 99, 40),
        word('para', 229, 99), word('avances', 250, 99),
        word('$20,204,407', 54, 110, 60), word('$11,300,000', 167, 109, 60),
        word('Cupo', 54, 132), word('total', 75, 132),
        word('$22,600,000', 54, 143, 60),
    ])
    assert credit_limits([page]) == {'cupo_total': 22600000, 'cupo_disponible': 20204407}


def test_zero_and_missing_are_distinct():
    page = Page([word('Cupo', 54, 100), word('disponible', 75, 100, 40),
                 word('$0', 54, 110)])
    assert credit_limits([page]) == {'cupo_total': None, 'cupo_disponible': 0}
    assert credit_limits([Page([])])['cupo_disponible'] is None

def test_payment_amounts_are_read_from_their_own_columns():
    from core.pdf_geometry import credit_payment_amounts

    page = Page([
        word('Pago', 57, 324), word('minimo', 78, 324, 35),
        word('Pago', 181, 324), word('total', 202, 324, 20),
        word('$2,441,229', 57, 334, 55), word('$2,605,945', 181, 334, 55),
    ])
    assert credit_payment_amounts([page]) == {
        'min_payment': 2441229, 'total_payment': 2605945,
    }

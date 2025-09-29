from flask import Flask, render_template, redirect, url_for, request, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, SubmitField, FloatField, IntegerField
from wtforms.validators import DataRequired, Length, Email
from werkzeug.security import generate_password_hash, check_password_hash

# --- Configuración ---
app = Flask(__name__)
app.config['SECRET_KEY'] = 'clave_super_secreta'
app.config['SQLALCHEMY_DATABASE_URI'] = 'mysql+pymysql://root:1234@localhost/tienda'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

login_manager = LoginManager(app)
login_manager.login_view = "login"

# --- Modelos ---
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False)
    apellido = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(150), nullable=False)
    tarjetas = db.relationship('Tarjeta', backref='usuario', lazy=True)
    pedidos = db.relationship('Pedido', backref='usuario', lazy=True)

class Tarjeta(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    numero = db.Column(db.String(20), nullable=False)
    titular = db.Column(db.String(100), nullable=False)
    vencimiento = db.Column(db.String(5), nullable=False)
    cvv = db.Column(db.String(3), nullable=False)

class Producto(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False)
    descripcion = db.Column(db.Text)
    precio = db.Column(db.Float, nullable=False)
    stock = db.Column(db.Integer, default=0)
    imagen = db.Column(db.String(255))

class Pedido(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    total = db.Column(db.Float, nullable=False)
    estado = db.Column(db.String(50), default='pendiente')
    fecha = db.Column(db.DateTime, server_default=db.func.current_timestamp())
    productos = db.relationship('PedidoProducto', backref='pedido', lazy=True)

class PedidoProducto(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    pedido_id = db.Column(db.Integer, db.ForeignKey('pedido.id'), nullable=False)
    producto_id = db.Column(db.Integer, db.ForeignKey('producto.id'), nullable=False)
    cantidad = db.Column(db.Integer, default=1)

# --- Login Manager ---
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- Formularios ---
class RegisterForm(FlaskForm):
    nombre = StringField("Nombre", validators=[DataRequired()])
    apellido = StringField("Apellido", validators=[DataRequired()])
    email = StringField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Contraseña", validators=[DataRequired(), Length(min=4)])
    submit = SubmitField("Registrarse")

class LoginForm(FlaskForm):
    email = StringField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Contraseña", validators=[DataRequired()])
    submit = SubmitField("Ingresar")

class TarjetaForm(FlaskForm):
    numero = StringField("Número de tarjeta", validators=[DataRequired()])
    titular = StringField("Titular", validators=[DataRequired()])
    vencimiento = StringField("Vencimiento MM/AA", validators=[DataRequired()])
    cvv = StringField("CVV", validators=[DataRequired()])
    submit = SubmitField("Guardar tarjeta")

# --- Carrito en memoria ---
carrito_global = {}  # key=user_id, value=list de dict {id,nombre,precio,cantidad}

# --- Rutas ---
@app.route('/')
def index():
    return render_template("index.html")

@app.route('/register', methods=['GET','POST'])
def register():
    form = RegisterForm()
    if form.validate_on_submit():
        hashed_pw = generate_password_hash(form.password.data)
        user = User(nombre=form.nombre.data, apellido=form.apellido.data,
                    email=form.email.data, password=hashed_pw)
        db.session.add(user)
        db.session.commit()
        flash("Usuario creado con éxito. Ahora inicia sesión.", "success")
        return redirect(url_for("login"))
    return render_template("register.html", form=form)

@app.route('/login', methods=['GET','POST'])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data).first()
        if user and check_password_hash(user.password, form.password.data):
            login_user(user)
            return redirect(url_for("catalogo"))
        else:
            flash("Email o contraseña incorrectos", "danger")
    return render_template("login.html", form=form)

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for("index"))

# --- Catálogo ---
@app.route('/catalogo')
@login_required
def catalogo():
    productos = Producto.query.all()
    return render_template("catalogo.html", productos=productos)

@app.route('/agregar/<int:producto_id>')
@login_required
def agregar(producto_id):
    producto = Producto.query.get(producto_id)
    if not producto:
        flash("Producto no encontrado", "danger")
        return redirect(url_for("catalogo"))

    user_cart = carrito_global.get(current_user.id, [])
    # Revisar si ya está agregado
    for item in user_cart:
        if item["id"] == producto.id:
            item["cantidad"] += 1
            break
    else:
        user_cart.append({"id": producto.id, "nombre": producto.nombre, "precio": producto.precio, "cantidad":1})
    carrito_global[current_user.id] = user_cart
    flash(f"{producto.nombre} agregado al carrito", "success")
    return redirect(url_for("carrito"))

@app.route('/carrito')
@login_required
def carrito():
    user_cart = carrito_global.get(current_user.id, [])
    total = sum(item["precio"] for item in user_cart)
    return render_template("carrito.html", carrito=user_cart, total=total, user=current_user)

# --- Pago ---
@app.route('/pagar', methods=['GET','POST'])
@login_required
def pagar():
    user_cart = carrito_global.get(current_user.id, [])
    if not user_cart:
        flash("El carrito está vacío", "danger")
        return redirect(url_for("catalogo"))

    total = sum(item["precio"] for item in user_cart)  # <-- calcular total

    if request.method == "POST":
        pedido = Pedido(usuario_id=current_user.id, total=total, estado="pagado")
        db.session.add(pedido)
        db.session.commit()
        carrito_global[current_user.id] = []  # vaciar carrito
        return redirect(url_for("confirmacion"))

    tarjetas = Tarjeta.query.filter_by(user_id=current_user.id).all()  # si usas tarjetas
    return render_template("pago.html", carrito=user_cart, tarjetas=tarjetas, total=total)  # <-- pasar total

@app.route('/confirmacion')
@login_required
def confirmacion():
    return render_template("confirmacion.html")

@app.route('/tarjeta/nueva', methods=['GET','POST'])
@login_required
def nueva_tarjeta():
    form = TarjetaForm()
    if form.validate_on_submit():
        tarjeta = Tarjeta(
            usuario_id=current_user.id,
            numero=form.numero.data,
            titular=form.titular.data,
            vencimiento=form.vencimiento.data,
            cvv=form.cvv.data
        )
        db.session.add(tarjeta)
        db.session.commit()
        flash("Tarjeta agregada con éxito!", "success")
        return redirect(url_for("pagar"))
    return render_template("tarjeta.html", form=form)

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)
